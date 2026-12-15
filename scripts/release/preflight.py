import json
import os
import subprocess
import tomllib

from scripts.common import ROOT, JsonMapping, version


def check_versions() -> None:
    release = version()
    binding = tomllib.loads(
        (ROOT / "bindings/python/Cargo.toml").read_text(encoding="utf-8")
    )
    python = tomllib.loads(
        (ROOT / "bindings/python/pyproject.toml").read_text(encoding="utf-8")
    )
    if (
        binding["package"]["version"] != release
        or binding["dependencies"]["normalizer-tr"]["version"] != "=" + release
        or python["project"]["version"] != release
    ):
        raise RuntimeError("core, companion, and Python versions must agree")


def check_ci_run(run: JsonMapping, head: str) -> None:
    if (
        run.get("head_sha") != head
        or run.get("head_branch") != "main"
        or run.get("event") != "push"
        or run.get("status") != "completed"
        or run.get("conclusion") != "success"
    ):
        raise RuntimeError("latest main CI run for the tagged SHA is not successful")


def preflight(tag: str, repository: str) -> None:
    check_versions()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if tag != "v" + version():
        raise RuntimeError("publishing requires the matching version tag")
    if os.environ.get("GITHUB_REF", f"refs/tags/{tag}") != f"refs/tags/{tag}":
        raise RuntimeError("publish dispatch must select a tag, not a branch")
    tagged = subprocess.check_output(
        ["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], text=True
    ).strip()
    if tagged != head:
        raise RuntimeError("tag does not identify the checked-out source")
    subprocess.run(["git", "fetch", "--no-tags", "origin", "main"], check=True)
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", head, "origin/main"], check=True
    )
    payload = json.loads(
        subprocess.check_output(
            [
                "gh",
                "api",
                f"repos/{repository}/actions/workflows/ci.yml/runs?head_sha={head}&event=push&per_page=1",
            ],
            text=True,
        )
    )
    if not payload["workflow_runs"]:
        raise RuntimeError("no main CI run exists for the tagged SHA")
    run = payload["workflow_runs"][0]
    check_ci_run(run, head)
    print(f"Publication preflight passed: {head}, CI {run['html_url']}")
