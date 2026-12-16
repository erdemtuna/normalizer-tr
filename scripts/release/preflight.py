import json
import os
import subprocess
import tomllib

from scripts.common import (
    ROOT,
    JsonMapping,
    StableVersion,
    parse_stable_version,
    version,
)
from scripts.verification.changelog import (
    BEHAVIOR_CHANGES,
    BREAKING_CHANGES,
    entries,
    read,
)

FIRST_STABLE_MAJOR = 1


def release_level(previous: StableVersion, current: StableVersion) -> str:
    if current <= previous:
        raise RuntimeError(f"release version must increase from {previous}")
    if current[0] != previous[0]:
        return "major"
    return "minor" if current[1] != previous[1] else "patch"


def check_release_level(changelog: str, release: str) -> None:
    """Reject a release whose changelog sections need a higher version level."""
    current = parse_stable_version(release)
    if current is None:
        raise RuntimeError(f"release version is not X.Y.Z: {release}")
    found = entries(changelog)
    index = next(
        (position for position, item in enumerate(found) if item.title == release),
        None,
    )
    if index is None:
        raise RuntimeError(f"CHANGELOG.md has no finalized entry for {release}")
    notes = found[index]
    if misspelled := notes.misspelled_reserved_headings():
        written, reserved = misspelled[0]
        raise RuntimeError(
            f"{release} has '### {written}'; write the reserved '### {reserved}'"
        )
    previous = next(
        (
            parsed
            for item in found[index + 1 :]
            if (parsed := parse_stable_version(item.title)) is not None
        ),
        None,
    )
    if previous is None:
        return
    level = release_level(previous, current)
    if level == "patch":
        for heading in (BREAKING_CHANGES, BEHAVIOR_CHANGES):
            if notes.has_content(heading):
                raise RuntimeError(
                    f"{release} is a patch release but lists '### {heading}'; "
                    "use a minor or major version (see docs/compatibility.md)"
                )
    if (
        current[0] >= FIRST_STABLE_MAJOR
        and level != "major"
        and notes.has_content(BREAKING_CHANGES)
    ):
        raise RuntimeError(
            f"{release} lists '### {BREAKING_CHANGES}' but is not a major release"
        )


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
    check_release_level(read(ROOT), version())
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
