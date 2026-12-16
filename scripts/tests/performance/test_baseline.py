"""Performance baselines are exact PR bases or protected releases on main."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.performance.baseline import (
    PRE_V2_BASE_SHA,
    V2_REFERENCE_SHA,
    Baseline,
    Release,
    select_reference,
    trusted_baseline,
)

DISPATCH = "workflow_dispatch"


class ReleaseRepository:
    """A throwaway repository whose `origin/main` carries release tags."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "tag.gpgSign=false",
                *args,
            ],
            cwd=self.root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()

    def commit(self, tag: str | None = None, *, annotated: bool = True) -> str:
        self.git("commit", "--quiet", "--allow-empty", "--message", tag or "change")
        if tag is not None:
            self.git(
                "tag", *(["--annotate", "--message", tag] if annotated else []), tag
            )
        return self.git("rev-parse", "HEAD")

    def publish_main(self) -> None:
        self.git("update-ref", "refs/remotes/origin/main", "main")


class BaselineTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repository = ReleaseRepository(Path(directory.name) / "repository")

    def test_pr_bases_are_exact_and_only_the_pre_v2_base_is_substituted(
        self,
    ) -> None:
        pr_base = "a" * 40
        for event_name in ("pull_request", DISPATCH):
            with self.subTest(event_name=event_name):
                # A PR base wins without reading release history.
                self.assertEqual(
                    trusted_baseline(event_name, pr_base, Path("missing")),
                    Baseline(pr_base, pr_base),
                )
        self.assertEqual(
            select_reference(PRE_V2_BASE_SHA),
            Baseline(PRE_V2_BASE_SHA, V2_REFERENCE_SHA),
        )
        self.assertEqual(Baseline(pr_base, pr_base).summary(), "")

    def test_baselines_accept_only_exact_commits(self) -> None:
        for value in (
            "",
            " ",
            "v0.7.0",
            "refs/pull/1/head",
            "a" * 39,
            "A" * 40,
            "a" * 40 + "\nrevision=other",
        ):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(RuntimeError, "exact base commit"),
            ):
                trusted_baseline("pull_request", value, self.repository.root)

    def test_dispatch_measures_the_newest_earlier_release_on_main(self) -> None:
        repository = self.repository
        repository.commit("v0.1.0", annotated=False)
        repository.commit("v0.9.0")
        release = repository.commit("v0.10.0")
        repository.commit("v0.11.0-rc.1")
        repository.commit("v0.11")
        repository.commit()
        repository.publish_main()
        repository.git("switch", "--quiet", "--create", "feature")
        repository.commit("v9.0.0")
        repository.commit()
        selected = trusted_baseline(DISPATCH, "", repository.root)
        self.assertEqual(
            selected, Baseline(release, release, Release("v0.10.0", release))
        )
        self.assertIn(f"`v0.10.0` (`{release}`)", selected.summary())

    def test_dispatch_on_a_release_commit_measures_the_previous_release(self) -> None:
        previous = self.repository.commit("v1.0.0", annotated=False)
        self.repository.commit("v1.1.0")
        self.repository.publish_main()
        self.assertEqual(
            trusted_baseline(DISPATCH, "", self.repository.root).release,
            Release("v1.0.0", previous),
        )

    def test_dispatch_without_an_earlier_release_fails(self) -> None:
        self.repository.commit("v1.0.0-rc.1")
        self.repository.commit()
        self.repository.publish_main()
        with self.assertRaisesRegex(RuntimeError, "no earlier vX.Y.Z release"):
            trusted_baseline(DISPATCH, "", self.repository.root)
