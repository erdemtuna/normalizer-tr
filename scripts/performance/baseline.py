"""Trusted measurement baselines: the PR base or the latest earlier release on main."""

import subprocess
from pathlib import Path
from typing import NamedTuple

from scripts.common import COMMIT_SHA, StableVersion, parse_stable_version

PRE_V2_BASE_SHA = "e82bb205c091ca65d97ea8d24a7dcdb6d4fb511b"
V2_REFERENCE_SHA = "233c099cf25599ee13193d10e0a2260851f3eced"
# PR bases that predate version-two instrumentation, and the frozen reference
# measured instead; the comparison report accepts exactly these substitutions.
V2_INSTRUMENTED_REFERENCES = {PRE_V2_BASE_SHA: V2_REFERENCE_SHA}
DISPATCH_EVENT = "workflow_dispatch"
MAIN_BRANCH = "refs/remotes/origin/main"
RELEASE_TAG_PREFIX = "v"


class Release(NamedTuple):
    name: str
    sha: str


class Baseline(NamedTuple):
    """The base a run asked for, the base it measures, and any release used."""

    requested: str
    revision: str
    release: Release | None = None

    def summary(self) -> str:
        if self.release is None:
            return ""
        return (
            "## Performance baseline\n\n"
            f"Manual dispatch measures against release `{self.release.name}` "
            f"(`{self.release.sha}`).\n"
        )


def trusted_baseline(event_name: str, pr_base: str, root: Path) -> Baseline:
    """Select a PR run's exact base or a dispatch's release, never a supplied ref."""
    if not pr_base and event_name == DISPATCH_EVENT:
        release = latest_release(root)
        require_commit(release.sha)
        return Baseline(release.sha, release.sha, release)
    return select_reference(pr_base)


def select_reference(pr_base: str) -> Baseline:
    """Measure the exact PR base, substituting only the frozen pre-v2 reference."""
    require_commit(pr_base)
    return Baseline(pr_base, V2_INSTRUMENTED_REFERENCES.get(pr_base, pr_base))


def is_v2_instrumented_substitution(requested: str, measured: str) -> bool:
    return V2_INSTRUMENTED_REFERENCES.get(requested) == measured


def require_commit(value: str) -> None:
    if COMMIT_SHA.fullmatch(value) is None:
        raise RuntimeError("performance comparison requires an exact base commit")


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
    releases: list[tuple[StableVersion, Release]] = []
    for row in rows.splitlines():
        name, commit = row.split("\t")
        version = (
            parse_stable_version(name.removeprefix(RELEASE_TAG_PREFIX))
            if name.startswith(RELEASE_TAG_PREFIX)
            else None
        )
        if version is not None:
            releases.append((version, Release(name, commit)))
    if not releases:
        raise RuntimeError(
            "no earlier vX.Y.Z release on main; compare other bases locally"
        )
    return max(releases, key=lambda candidate: candidate[0])[1]
