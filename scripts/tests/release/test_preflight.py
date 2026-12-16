import json
import subprocess
import unittest
from unittest.mock import patch

from scripts.common import ROOT, parse_stable_version, version
from scripts.release.preflight import (
    check_ci_run,
    check_release_level,
    check_versions,
    preflight,
)
from scripts.verification.changelog import entries, read

VERSION = version()


def changelog(release: str, previous: str, *headings: str) -> str:
    sections = "".join(f"### {heading}\n\n- Listed.\n\n" for heading in headings)
    return (
        "# Changelog\n\n## Unreleased\n\n### Behavior changes\n\n- Pending.\n\n"
        f"## {release} - 2026-12-20\n\nSummary.\n\n{sections}### Added\n\n- New.\n\n"
        f"## {previous} - 2026-12-11\n\n### Breaking changes\n\n- Older.\n"
    )


# The checked-out version is unreleased between its bump and its release, so the
# preflight tests read a changelog in which it is finalized.
RELEASED = changelog(VERSION, "0.0.0")


class ReleaseLevelTests(unittest.TestCase):
    def test_patch_releases_cannot_list_behavior_or_breaking_changes(self) -> None:
        check_release_level(changelog("0.10.1", "0.10.0"), "0.10.1")
        for heading in ("Behavior changes", "Breaking changes"):
            with (
                self.subTest(heading=heading),
                self.assertRaisesRegex(RuntimeError, "patch release"),
            ):
                check_release_level(changelog("0.10.1", "0.10.0", heading), "0.10.1")

    def test_minor_releases_carry_behavior_and_only_pre_stable_breaks(self) -> None:
        both = ("Breaking changes", "Behavior changes")
        check_release_level(changelog("0.11.0", "0.10.2", *both), "0.11.0")
        check_release_level(changelog("1.1.0", "1.0.0", "Behavior changes"), "1.1.0")
        check_release_level(changelog("2.0.0", "1.4.1", *both), "2.0.0")
        with self.assertRaisesRegex(RuntimeError, "not a major release"):
            check_release_level(changelog("1.1.0", "1.0.0", *both), "1.1.0")

    def test_release_needs_its_own_increasing_entry(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no finalized entry"):
            check_release_level(changelog("0.11.0", "0.10.0"), "0.12.0")
        with self.assertRaisesRegex(RuntimeError, "must increase"):
            check_release_level(changelog("0.10.0", "0.10.0"), "0.10.0")
        with self.assertRaisesRegex(RuntimeError, "not X.Y.Z"):
            check_release_level(changelog("0.11.0", "0.10.0"), "0.11")
        check_release_level("## 0.3.0\n\n### Behavior changes\n\n- First.\n", "0.3.0")

    def test_misspelled_reserved_headings_cannot_bypass_the_level_check(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "reserved '### Behavior changes'"):
            check_release_level(
                changelog("0.10.1", "0.10.0", "Behaviour changes"), "0.10.1"
            )

    def test_repository_history_is_classified(self) -> None:
        text = read(ROOT)
        latest = next(
            item.title for item in entries(text) if parse_stable_version(item.title)
        )
        check_release_level(text, latest)
        check_release_level(text, "0.9.0")
        with self.assertRaisesRegex(RuntimeError, "0.8.2 is a patch release"):
            check_release_level(text, "0.8.2")


class PreflightTests(unittest.TestCase):
    def test_versions_are_consistent(self) -> None:
        check_versions()

    def test_exact_main_ci_revision_is_required(self) -> None:
        run = {
            "head_sha": "abc",
            "head_branch": "main",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
        }
        check_ci_run(run, "abc")
        for change in (
            {"head_sha": "other"},
            {"head_branch": "feature"},
            {"event": "pull_request"},
            {"status": "in_progress"},
            {"conclusion": "failure"},
            {"conclusion": "cancelled"},
        ):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                check_ci_run({**run, **change}, "abc")

    def test_preflight_rejects_wrong_tag_and_unreviewed_history(self) -> None:
        with (
            patch(
                "scripts.release.preflight.read",
                return_value=changelog("99.0.1", "99.0.0"),
            ),
            patch("scripts.release.preflight.subprocess.check_output") as git,
            self.assertRaisesRegex(RuntimeError, f"no finalized entry for {VERSION}"),
        ):
            preflight("v" + VERSION, "owner/repo")
        git.assert_not_called()
        with (
            patch("scripts.release.preflight.read", return_value=RELEASED),
            patch(
                "scripts.release.preflight.subprocess.check_output",
                return_value="abc\n",
            ),
            patch.dict(
                "scripts.release.preflight.os.environ",
                {"GITHUB_REF": "refs/tags/v" + VERSION},
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "version tag"):
                preflight("v99.0.0", "owner/repo")
            with (
                patch(
                    "scripts.release.preflight.subprocess.run",
                    side_effect=[
                        None,
                        subprocess.CalledProcessError(1, ["git", "merge-base"]),
                    ],
                ),
                self.assertRaises(subprocess.CalledProcessError),
            ):
                preflight("v" + VERSION, "owner/repo")

    def test_preflight_checks_tag_source_and_latest_ci(self) -> None:
        head = "abc"
        success = {
            "head_sha": head,
            "head_branch": "main",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "html_url": "https://ci/run",
        }
        with (
            patch.dict(
                "scripts.release.preflight.os.environ",
                {"GITHUB_REF": "refs/tags/v" + VERSION},
            ),
            patch("scripts.release.preflight.read", return_value=RELEASED),
        ):
            for runs, error in (
                ([], "no main CI"),
                ([{**success, "conclusion": "failure"}], "not successful"),
            ):
                with (
                    patch(
                        "scripts.release.preflight.subprocess.check_output",
                        side_effect=[head, head, json.dumps({"workflow_runs": runs})],
                    ),
                    patch("scripts.release.preflight.subprocess.run"),
                    self.assertRaisesRegex(RuntimeError, error),
                ):
                    preflight("v" + VERSION, "owner/repo")
            with (
                patch(
                    "scripts.release.preflight.subprocess.check_output",
                    side_effect=[head, "different"],
                ),
                self.assertRaisesRegex(RuntimeError, "checked-out source"),
            ):
                preflight("v" + VERSION, "owner/repo")
            with (
                patch(
                    "scripts.release.preflight.subprocess.check_output",
                    side_effect=[head, head, json.dumps({"workflow_runs": [success]})],
                ),
                patch("scripts.release.preflight.subprocess.run"),
            ):
                preflight("v" + VERSION, "owner/repo")
