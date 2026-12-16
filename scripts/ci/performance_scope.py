import json
import os
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from scripts.common import COMMIT_SHA, ROOT, append_to_file_from_env

from .scope import changed_paths

PERFORMANCE_FILES = {
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "benches/latency.rs",
    "benches/corpus.json",
    "benches/intent-corpus.json",
    "scripts/common.py",
    "scripts/__init__.py",
    "scripts/verify.ps1",
    "scripts/rust/contract_probe.rs",
    "scripts/python/wheel_consumer.py",
    ".github/workflows/performance.yml",
}
PERFORMANCE_PREFIXES = (
    "src/",
    "benches/latency/",
    "tests/fixtures/",
    "tests/support/",
)
MEASUREMENT_PACKAGES = ("scripts/ci/", "scripts/performance/", "scripts/verification/")


def performance_changes(paths: Iterable[str]) -> bool:
    return any(
        not path.endswith(".md")
        and (
            path in PERFORMANCE_FILES
            or path.startswith(PERFORMANCE_PREFIXES)
            or (path.startswith(MEASUREMENT_PACKAGES) and path.endswith(".py"))
        )
        for path in paths
    )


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
        paths = changed_paths(base, ROOT)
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
