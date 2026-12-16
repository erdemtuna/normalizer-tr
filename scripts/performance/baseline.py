"""Trusted measurement baselines: the PR base or the latest earlier release on main."""

import re
import subprocess
from pathlib import Path
from typing import NamedTuple

from scripts.ci.scope import COMMIT_SHA

PRE_V2_BASE_SHA = "e82bb205c091ca65d97ea8d24a7dcdb6d4fb511b"
V2_REFERENCE_SHA = "233c099cf25599ee13193d10e0a2260851f3eced"
MAIN_BRANCH = "refs/remotes/origin/main"
RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


class Baseline(NamedTuple):
    requested: str
    revision: str


class Release(NamedTuple):
    name: str
    sha: str


def select_reference(pr_base: str, release_base: str) -> Baseline:
    """Measure the exact PR base, or the dispatch release, never a supplied ref."""
    requested = pr_base or release_base
    if COMMIT_SHA.fullmatch(requested) is None:
        raise RuntimeError("performance comparison requires an exact base commit")
    if pr_base == PRE_V2_BASE_SHA:
        return Baseline(requested, V2_REFERENCE_SHA)
    return Baseline(requested, requested)


def latest_release(root: Path) -> Release:
    """Return the newest `vX.Y.Z` tag on main's history before the checked-out HEAD.

    Release tags are protected by a repository ruleset; requiring the tag to be
    reachable from the merge base keeps branch-only tags out of the baseline.
    """

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True
        ).strip()

    merge_base = git("merge-base", "HEAD", MAIN_BRANCH)
    rows = git(
        "for-each-ref",
        f"--merged={merge_base}",
        "--no-contains=HEAD",
        # Annotated tags peel to their commit; lightweight tags already name one.
        "--format=%(refname:strip=2)%09"
        "%(if)%(*objectname)%(then)%(*objectname)%(else)%(objectname)%(end)",
        "refs/tags/v*",
    )
    releases: list[tuple[tuple[int, ...], Release]] = []
    for row in rows.splitlines():
        name, commit = row.split("\t")
        match = RELEASE_TAG.fullmatch(name)
        if match is not None:
            version = tuple(int(part) for part in match.groups())
            releases.append((version, Release(name, commit)))
    if not releases:
        raise RuntimeError(
            "no earlier vX.Y.Z release on main; compare other bases locally"
        )
    return max(releases, key=lambda candidate: candidate[0])[1]
