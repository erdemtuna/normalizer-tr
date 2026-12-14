"""Small CI decisions shared with their failure-path tests."""

import argparse
import json
import os
import re
import subprocess
import tomllib
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from .common import ROOT

DEPENDENCY_FILES = {
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "bindings/python/Cargo.toml",
    "bindings/python/pyproject.toml",
    "bindings/python/requirements-dev.in",
    "bindings/python/requirements-dev.txt",
    "bindings/python/constraints.lock",
    "bindings/wasm/Cargo.toml",
    ".github/dependabot.yml",
}
PORTABILITY_PACKAGES = {
    "colorama",
    "pywin32-ctypes",
    "secretstorage",
    "importlib-metadata",
    "backports-tarfile",
}
PERFORMANCE_FILES = {
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "benches/latency.rs",
    "benches/corpus.json",
    "benches/intent-corpus.json",
    "scripts/common.py",
    "scripts/ci_checks.py",
    "scripts/performance_comparison.py",
    "scripts/performance_report.py",
    "scripts/performance_summary.py",
    "scripts/verification.py",
    "scripts/verify.ps1",
    "scripts/rust/contract_probe.rs",
    ".github/workflows/performance.yml",
}
PERFORMANCE_PREFIXES = (
    "src/",
    "benches/latency/",
    "tests/fixtures/",
    "tests/support/",
)
SCOPE_JOB = "scope"
AUDIT_JOB = "advisories"
SCOPED_JOBS = ("windows", "msrv", "portable-binding", "browser-wasm", "contracts")
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class PathScope:
    """Paths that provably affect only `jobs`; every other path selects full CI."""

    name: str
    jobs: frozenset[str]
    files: frozenset[str] = frozenset()
    prefixes: tuple[str, ...] = ()

    def matches(self, path: str) -> bool:
        return path in self.files or path.startswith(self.prefixes)


# Add a scope only with evidence that no other CI job reads its paths, plus a test.
NARROW_SCOPES = (
    PathScope(
        "presentation",
        frozenset(),
        files=frozenset({"SECURITY.md", ".github/PULL_REQUEST_TEMPLATE.md"}),
        prefixes=("assets/", ".github/ISSUE_TEMPLATE/"),
    ),
    PathScope(
        "browser assets",
        frozenset({"browser-wasm"}),
        prefixes=("bindings/wasm/playground/", "bindings/wasm/tests/"),
    ),
    PathScope(
        "JavaScript tooling",
        frozenset({"browser-wasm"}),
        files=frozenset(
            {
                "package.json",
                "package-lock.json",
                "biome.json",
                "tsconfig.json",
                "tsconfig.node.json",
                "tsconfig.worker.json",
            }
        ),
    ),
    PathScope(
        "Python tool lock",
        frozenset({"windows", "portable-binding"}),
        files=frozenset(
            {
                "bindings/python/requirements-dev.in",
                "bindings/python/requirements-dev.txt",
            }
        ),
    ),
)


def package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def append_to_file_from_env(variable: str, text: str) -> None:
    """Append to a GitHub Actions file command such as `GITHUB_OUTPUT`."""
    with Path(os.environ[variable]).open("a", encoding="utf-8") as stream:
        stream.write(text)


def read_requirements(path: Path, *, source: bool = False) -> dict[str, str | None]:
    """Read exact pins; only `source` inputs may leave portability packages unpinned."""
    requirements: dict[str, str | None] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        match = re.fullmatch(
            r"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:==([A-Za-z0-9][A-Za-z0-9.!+_-]*))?",
            line,
        )
        if not match:
            raise RuntimeError(f"{path}:{number}: expected an exact package pin")
        name = package_name(match[1])
        version = match[2]
        if name in requirements:
            raise RuntimeError(f"{path}:{number}: duplicate package: {name}")
        if version is None and not (source and name in PORTABILITY_PACKAGES):
            raise RuntimeError(f"{path}:{number}: missing exact pin: {name}")
        requirements[name] = version
    if not requirements:
        raise RuntimeError(f"empty tool requirements: {path}")
    return requirements


def tool_version(name: str, root: Path = ROOT) -> str:
    source = read_requirements(
        root / "bindings/python/requirements-dev.in", source=True
    )
    name = package_name(name)
    pin = source.get(name)
    if not pin:
        raise RuntimeError(f"no direct tool pin: {name}")
    pins = read_requirements(root / "bindings/python/requirements-dev.txt")
    if pins.get(name) != pin:
        raise RuntimeError(f"development lock differs: {name}")
    return pin


def check_installed_tools(
    tools: Iterable[str] | None = None, root: Path = ROOT
) -> None:
    # Lazy: the CI scope job runs this module on a bare Python without packaging.
    from packaging.requirements import Requirement  # noqa: PLC0415 - bare CI Python
    from packaging.version import Version  # noqa: PLC0415 - bare CI Python

    source = read_requirements(
        root / "bindings/python/requirements-dev.in", source=True
    )
    pins = read_requirements(root / "bindings/python/requirements-dev.txt")
    roots = list(source) if tools is None else [package_name(name) for name in tools]
    if not roots or any(name not in source for name in roots):
        raise RuntimeError(f"unknown or empty tool selection: {roots}")
    installed = {
        package_name(dist.metadata["Name"]): dist for dist in metadata.distributions()
    }
    pending: list[tuple[str, set[str]]] = [(name, set()) for name in roots]
    visited: dict[str, set[str]] = {}
    while pending:
        name, extras = pending.pop()
        if name in visited and extras <= visited[name]:
            continue
        extras = visited.get(name, set()) | extras
        visited[name] = extras
        pin = pins.get(name)
        if pin is None or name not in installed:
            raise RuntimeError(f"tool dependency is not installed and pinned: {name}")
        dist = installed[name]
        if Version(dist.version) != Version(pin):
            raise RuntimeError(f"installed tool dependency differs from lock: {name}")
        for raw in dist.requires or []:
            requirement = Requirement(raw)
            if requirement.marker and not any(
                requirement.marker.evaluate({"extra": extra}) for extra in extras | {""}
            ):
                continue
            dependency = package_name(requirement.name)
            if dependency not in installed or not requirement.specifier.contains(
                installed[dependency].version, prereleases=True
            ):
                raise RuntimeError(f"unsatisfied tool dependency: {name}: {raw}")
            pending.append((dependency, set(requirement.extras)))


def dependency_changes(paths: Iterable[str]) -> bool:
    return any(
        path in DEPENDENCY_FILES or path.startswith(".github/workflows/")
        for path in paths
    )


def performance_changes(paths: Iterable[str]) -> bool:
    return any(
        not path.endswith(".md")
        and (
            path in PERFORMANCE_FILES
            or path.startswith(PERFORMANCE_PREFIXES)
            or (path.startswith("scripts/compare_") and path.endswith(".py"))
        )
        for path in paths
    )


def select_jobs(paths: Collection[str]) -> frozenset[str]:
    """Return the scoped CI jobs a change can affect, failing open to all jobs."""
    if not paths:
        return frozenset(SCOPED_JOBS)
    selected: set[str] = set()
    for path in paths:
        scope = next((scope for scope in NARROW_SCOPES if scope.matches(path)), None)
        if scope is None:
            return frozenset(SCOPED_JOBS)
        selected |= scope.jobs
    return frozenset(selected)


def changed_paths(base: str) -> list[str]:
    """List paths changed from `base` to HEAD, keeping both sides of renames."""
    paths = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
        cwd=ROOT,
        text=True,
    ).split("\0")
    return [path for path in paths if path]


def select_ci_scope(event_name: str, base: str | None) -> None:
    # Unlike performance evidence (latest push), the gate must cover the whole PR.
    diff_base = base or None
    if event_name == "pull_request" and (
        diff_base is None or COMMIT_SHA.fullmatch(diff_base) is None
    ):
        raise RuntimeError("CI scope requires the exact pull request base commit")
    paths = None if diff_base is None else changed_paths(diff_base)
    audit = paths is None or dependency_changes(paths)
    if event_name == "pull_request" and paths is not None:
        jobs = select_jobs(paths)
        reason = f"Checked {len(paths)} changed paths from PR base {diff_base}."
    else:
        jobs = frozenset(SCOPED_JOBS)
        reason = f"`{event_name}` runs every job."
    outputs = [f"audit={str(audit).lower()}"] + [
        f"{job}={str(job in jobs).lower()}" for job in SCOPED_JOBS
    ]
    skipped = [job for job in SCOPED_JOBS if job not in jobs]
    summary = (
        f"## CI scope\n\n{reason}\n\n"
        f"Run: {', '.join(job for job in SCOPED_JOBS if job in jobs) or 'none'}\n\n"
        f"Skipped: {', '.join(skipped) or 'none'}\n"
    )
    append_to_file_from_env("GITHUB_OUTPUT", "\n".join(outputs) + "\n")
    append_to_file_from_env("GITHUB_STEP_SUMMARY", summary)


def performance_scope_base(
    event_name: str, action: str | None, before: object, pr_base: object
) -> str | None:
    """Select the exact diff base; event-derived bases are validated, not trusted."""
    if event_name == "workflow_dispatch":
        return None
    if event_name != "pull_request" or action not in (
        "opened",
        "reopened",
        "synchronize",
    ):
        raise RuntimeError("unsupported performance-scope event")
    base = before if action == "synchronize" else pr_base
    if not isinstance(base, str) or COMMIT_SHA.fullmatch(base) is None:
        raise RuntimeError("performance scope requires the exact event base commit")
    return base


def select_performance_changes(base_checkout: Path | None) -> None:
    event_name = os.environ["GITHUB_EVENT_NAME"]
    # The GitHub event payload is untyped JSON; `performance_scope_base` validates it.
    event: dict[str, Any] = {}
    if event_name == "pull_request":
        event = json.loads(
            Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")
        )
    base = performance_scope_base(
        event_name,
        event.get("action"),
        event.get("before"),
        event.get("pull_request", {}).get("base", {}).get("sha"),
    )
    if base is None:
        run = True
        reason = "Manual dispatch requests a complete measurement."
    else:
        if base_checkout is None:
            raise RuntimeError("performance scope requires the event-base checkout")
        base_checkout = base_checkout.resolve()
        actual = subprocess.check_output(
            ["git", "-C", str(base_checkout), "rev-parse", "HEAD"], text=True
        ).strip()
        if actual != base:
            raise RuntimeError("performance-scope checkout differs from event base")
        subprocess.run(
            [
                "git",
                "fetch",
                "--no-tags",
                "--update-shallow",
                str(base_checkout),
                "HEAD",
            ],
            cwd=ROOT,
            check=True,
        )
        paths = changed_paths(base)
        run = performance_changes(paths)
        kind = "latest push" if event["action"] == "synchronize" else "full PR"
        reason = f"Checked {kind} changes from {base}: " + (
            "measurement inputs/code changed."
            if run
            else "no measurement inputs/code changed."
        )
    append_to_file_from_env("GITHUB_OUTPUT", f"run={str(run).lower()}\n")
    append_to_file_from_env(
        "GITHUB_STEP_SUMMARY", f"## Performance scope\n\n{reason}\n"
    )


def require_ci(needs: Mapping[str, Mapping[str, Any]]) -> None:
    """Accept a skipped scoped job only when the successful scope job deselected it."""
    if not needs:
        raise RuntimeError("required CI jobs are missing")
    scope = needs.get(SCOPE_JOB, {})
    selection = (scope.get("outputs") or {}) if scope.get("result") == "success" else {}
    failures = [
        f"{job}: missing"
        for job in (SCOPE_JOB, AUDIT_JOB, *SCOPED_JOBS)
        if job not in needs
    ]
    for job, state in needs.items():
        result = state.get("result")
        deselected = job in SCOPED_JOBS and selection.get(job) == "false"
        if result != "success" and not (result == "skipped" and deselected):
            failures.append(f"{job}: {result}")
    if failures:
        raise RuntimeError(
            "required CI jobs did not all succeed: " + ", ".join(failures)
        )


def check_tool_pins(root: Path = ROOT) -> None:
    if (root / "bindings/python/constraints.lock").exists():
        raise RuntimeError("retired constraints file remains")
    requirements = read_requirements(
        root / "bindings/python/requirements-dev.in", source=True
    )
    constraints = read_requirements(root / "bindings/python/requirements-dev.txt")
    for name, version in requirements.items():
        if name not in constraints or (
            version is not None and constraints[name] != version
        ):
            raise RuntimeError(f"development lock differs: {name}")
    build = tomllib.loads(
        (root / "bindings/python/pyproject.toml").read_text(encoding="utf-8")
    )["build-system"]["requires"]
    maturin = [
        requirement
        for requirement in build
        if package_name(requirement.partition("==")[0]) == "maturin"
    ]
    if maturin != [f"maturin=={requirements.get('maturin')}"]:
        raise RuntimeError("build-system pins a different maturin")
    for workflow in (root / ".github/workflows").glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        for name, _version in re.findall(r"\b([A-Za-z0-9_-]+)==([0-9.]+)", text):
            if package_name(name) in requirements:
                raise RuntimeError(f"{workflow.name} duplicates a tool pin: {name}")
        if re.search(r'maturin-version:\s*["\']?[0-9]', text):
            raise RuntimeError(f"{workflow.name} duplicates the maturin action pin")
        if "constraints.lock" in text:
            raise RuntimeError(f"{workflow.name} references the retired constraints")
    verification = root / "scripts/verify.ps1"
    if verification.exists():
        text = verification.read_text(encoding="utf-8")
        if "constraints.lock" in text or any(
            package_name(name) in requirements
            for name in re.findall(r"\b([A-Za-z0-9_-]+)==[0-9.]+", text)
        ):
            raise RuntimeError("verify.ps1 duplicates or uses retired tool pins")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "gate",
            "scope",
            "pins",
            "tool-version",
            "installed",
            "performance-reference",
            "performance-scope",
        ),
    )
    parser.add_argument("--base")
    parser.add_argument("--tool")
    parser.add_argument("--tools", nargs="+")
    parser.add_argument("--base-checkout", type=Path)
    args = parser.parse_args()
    if args.action == "gate":
        require_ci(json.loads(os.environ["CI_NEEDS"]))
    elif args.action == "scope":
        select_ci_scope(os.environ["GITHUB_EVENT_NAME"], args.base)
    elif args.action == "pins":
        check_tool_pins()
    elif args.action == "tool-version":
        if not args.tool:
            parser.error("tool-version requires --tool")
        print(tool_version(args.tool))
    elif args.action == "installed":
        check_installed_tools(args.tools)
    elif args.action == "performance-reference":
        # Lazy: keep the required scope and gate entry points free of the performance stack.
        from .compare_performance import select_reference  # noqa: PLC0415

        reference = select_reference(
            os.environ.get("PR_BASE_SHA", ""),
            os.environ.get("REQUESTED_BASE_REF", ""),
        )
        append_to_file_from_env("GITHUB_OUTPUT", f"reference={reference}\n")
    elif args.action == "performance-scope":
        select_performance_changes(args.base_checkout)


if __name__ == "__main__":
    main()
