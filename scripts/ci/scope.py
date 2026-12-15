import os
import re
import subprocess
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

from scripts.common import ROOT

from .dependencies import BINDING_PROJECT, DEVELOPMENT_LOCK, DEVELOPMENT_PROJECT

DEPENDENCY_FILES = {
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "bindings/python/Cargo.toml",
    BINDING_PROJECT,
    "bindings/wasm/Cargo.toml",
    DEVELOPMENT_PROJECT,
    DEVELOPMENT_LOCK,
    ".github/dependabot.yml",
}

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


def append_to_file_from_env(variable: str, text: str) -> None:
    """Append to a GitHub Actions file command such as `GITHUB_OUTPUT`."""
    with Path(os.environ[variable]).open("a", encoding="utf-8") as stream:
        stream.write(text)


def dependency_changes(paths: Iterable[str]) -> bool:
    return any(
        path in DEPENDENCY_FILES or path.startswith(".github/workflows/")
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


def changed_paths(base: str, root: Path) -> list[str]:
    """List paths changed from `base` to HEAD, keeping both sides of renames."""
    paths = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
        cwd=root,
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
    paths = None if diff_base is None else changed_paths(diff_base, ROOT)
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
