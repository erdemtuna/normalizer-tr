import json
import subprocess
import unittest
from unittest.mock import patch

from scripts.common import version
from scripts.release.preflight import check_ci_run, check_versions, preflight

VERSION = version()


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
        with patch.dict(
            "scripts.release.preflight.os.environ",
            {"GITHUB_REF": "refs/tags/v" + VERSION},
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
