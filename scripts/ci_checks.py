"""Small CI decisions shared with their failure-path tests."""

import argparse
import json
import os
import re
import subprocess
import tomllib
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .common import ROOT

DEPENDENCY_FILES = {
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "bindings/python/Cargo.toml",
    "bindings/python/pyproject.toml",
    "bindings/wasm/Cargo.toml",
    "pyproject.toml",
    "uv.lock",
    ".github/dependabot.yml",
}
DEVELOPMENT_PROJECT = "pyproject.toml"
DEVELOPMENT_LOCK = "uv.lock"
BINDING_PROJECT = "bindings/python/pyproject.toml"
RETIRED_TOOL_FILES = (
    "bindings/python/constraints.lock",
    "bindings/python/requirements-dev.in",
    "bindings/python/requirements-dev.txt",
)
EXACT_PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)")
# `tool==1.2` installer pins and `tool@1.2` runner pins such as `uvx ruff@0.17.6`.
INSTALLER_PIN = re.compile(r"\b([A-Za-z0-9_-]+)(?:==|@)v?[0-9][0-9.]*\b")
SETUP_UV_USE = re.compile(r"\buses:\s*['\"]?astral-sh/setup-uv@")
SETUP_UV_VERSION = re.compile(r"(?<![\w-])version\s*:")
STEP_START = re.compile(r"^\s*-\s")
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
    "scripts/performance_native.py",
    "scripts/performance_outcomes.py",
    "scripts/performance_python.py",
    "scripts/performance_report.py",
    "scripts/performance_schema.py",
    "scripts/performance_summary.py",
    "scripts/performance_workloads.py",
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
        "Python development environment",
        frozenset({"windows", "portable-binding"}),
        files=frozenset({DEVELOPMENT_PROJECT, DEVELOPMENT_LOCK}),
    ),
)


def package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def append_to_file_from_env(variable: str, text: str) -> None:
    """Append to a GitHub Actions file command such as `GITHUB_OUTPUT`."""
    with Path(os.environ[variable]).open("a", encoding="utf-8") as stream:
        stream.write(text)


def read_tool_pins(root: Path = ROOT) -> dict[str, str]:
    """Return the exact direct tool pins declared by the development dependency groups."""
    project = tomllib.loads((root / DEVELOPMENT_PROJECT).read_text(encoding="utf-8"))
    pins: dict[str, str] = {}
    for group, entries in project.get("dependency-groups", {}).items():
        for entry in entries:
            if isinstance(entry, dict) and entry.keys() == {"include-group"}:
                continue
            match = EXACT_PIN.fullmatch(entry) if isinstance(entry, str) else None
            if not match:
                raise RuntimeError(f"{group}: expected an exact tool pin: {entry!r}")
            name, version = package_name(match[1]), match[2]
            if pins.setdefault(name, version) != version:
                raise RuntimeError(f"conflicting tool pins: {name}")
    if not pins:
        raise RuntimeError("no development tool pins")
    return pins


def read_locked_versions(root: Path = ROOT) -> dict[str, str]:
    """Return every registry package in the universal lock, on any platform."""
    lock = tomllib.loads((root / DEVELOPMENT_LOCK).read_text(encoding="utf-8"))
    versions: dict[str, str] = {}
    for package in lock.get("package", []):
        if "registry" not in package.get("source", {}):
            continue
        name = package_name(package["name"])
        # A forked resolution would otherwise drop one version from pin checks and audits.
        if versions.setdefault(name, package["version"]) != package["version"]:
            raise RuntimeError(f"multiple locked versions are unsupported: {name}")
    return versions


def write_locked_requirements(output: Path, root: Path = ROOT) -> None:
    """Write marker-free exact pins so audits cover every platform's packages."""
    pins = sorted(read_locked_versions(root).items())
    if not pins:
        raise RuntimeError("no locked development packages")
    output.write_text(
        "".join(f"{name}=={version}\n" for name, version in pins), encoding="utf-8"
    )


def check_locked_pins(pins: Mapping[str, str], root: Path) -> None:
    locked = read_locked_versions(root)
    for name, version in pins.items():
        if locked.get(name) != version:
            raise RuntimeError(f"development lock differs: {name}")


def tool_version(name: str, root: Path = ROOT) -> str:
    pins = read_tool_pins(root)
    name = package_name(name)
    if name not in pins:
        raise RuntimeError(f"no direct tool pin: {name}")
    check_locked_pins({name: pins[name]}, root)
    return pins[name]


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
    for retired in RETIRED_TOOL_FILES:
        if (root / retired).exists():
            raise RuntimeError(f"retired tool lock remains: {retired}")
    pins = read_tool_pins(root)
    check_locked_pins(pins, root)
    build = tomllib.loads((root / BINDING_PROJECT).read_text(encoding="utf-8"))[
        "build-system"
    ]["requires"]
    maturin = [
        requirement
        for requirement in build
        if package_name(requirement.partition("==")[0]) == "maturin"
    ]
    if maturin != [f"maturin=={pins.get('maturin')}"]:
        raise RuntimeError("build-system pins a different maturin")
    pinned_tools = {*pins, "uv"}
    for consumer in tool_consumers(root):
        text = consumer.read_text(encoding="utf-8")
        for name in INSTALLER_PIN.findall(text):
            if package_name(name) in pinned_tools:
                raise RuntimeError(f"{consumer.name} duplicates a tool pin: {name}")
        if re.search(r'maturin-version:\s*["\']?[0-9]', text):
            raise RuntimeError(f"{consumer.name} duplicates the maturin action pin")
        if any(map(SETUP_UV_VERSION.search, setup_uv_steps(text))):
            raise RuntimeError(f"{consumer.name} duplicates the uv required-version")
        if any(Path(retired).name in text for retired in RETIRED_TOOL_FILES):
            raise RuntimeError(f"{consumer.name} references a retired tool lock")


def tool_consumers(root: Path) -> list[Path]:
    """Workflow, composite-action and local scripts that install development tools."""
    github = root / ".github"
    consumers = [
        *github.glob("workflows/*.y*ml"),
        *github.glob("actions/**/action.y*ml"),
    ]
    verification = root / "scripts/verify.ps1"
    if verification.exists():
        consumers.append(verification)
    return sorted(consumers)


def setup_uv_steps(workflow: str) -> list[str]:
    """Return the text of each workflow step that uses astral-sh/setup-uv."""
    lines = workflow.splitlines()
    steps = []
    for number, line in enumerate(lines):
        if not SETUP_UV_USE.search(line):
            continue
        start = number
        while start > 0 and not STEP_START.match(lines[start]):
            start -= 1
        step_indent = indentation(lines[start])
        end = number + 1
        while end < len(lines) and (
            not lines[end].strip() or indentation(lines[end]) > step_indent
        ):
            end += 1
        steps.append("\n".join(lines[start:end]))
    return steps


def indentation(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "gate",
            "scope",
            "pins",
            "tool-version",
            "locked-requirements",
            "performance-reference",
            "performance-scope",
        ),
    )
    parser.add_argument("--base")
    parser.add_argument("--tool")
    parser.add_argument("--output", type=Path)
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
    elif args.action == "locked-requirements":
        if not args.output:
            parser.error("locked-requirements requires --output")
        write_locked_requirements(args.output)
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
