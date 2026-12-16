import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.ci.checks import main
from scripts.common import ROOT
from scripts.performance.baseline import (
    PRE_V2_BASE_SHA,
    V2_REFERENCE_SHA,
    Baseline,
    Release,
)


class CiTests(unittest.TestCase):
    def run_reference(self, environment: dict[str, str], root: Path) -> Path:
        output = root / "outputs"
        with (
            patch("sys.argv", ["ci-checks", "performance-reference"]),
            patch.dict(
                "os.environ",
                {
                    "GITHUB_OUTPUT": str(output),
                    "GITHUB_STEP_SUMMARY": str(root / "summary"),
                    **environment,
                },
            ),
        ):
            main()
        return output

    def test_performance_reference_writes_both_revisions_and_the_release(
        self,
    ) -> None:
        release = Release("v1.2.3", "d" * 40)
        for event_name, pr_base, selected, summary in (
            (
                "pull_request",
                PRE_V2_BASE_SHA,
                Baseline(PRE_V2_BASE_SHA, V2_REFERENCE_SHA),
                False,
            ),
            (
                "workflow_dispatch",
                "",
                Baseline(release.sha, release.sha, release),
                True,
            ),
        ):
            with (
                self.subTest(event_name=event_name),
                tempfile.TemporaryDirectory() as directory,
                patch(
                    "scripts.performance.baseline.trusted_baseline",
                    return_value=selected,
                ) as choose,
            ):
                root = Path(directory)
                output = self.run_reference(
                    {"PR_BASE_SHA": pr_base, "GITHUB_EVENT_NAME": event_name}, root
                )
                choose.assert_called_once_with(event_name, pr_base, ROOT)
                self.assertEqual(
                    output.read_text(),
                    f"requested={selected.requested}\nrevision={selected.revision}\n",
                )
                self.assertEqual((root / "summary").exists(), summary)

    def test_missing_performance_baseline_cannot_emit_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "exact base"):
                self.run_reference(
                    {"PR_BASE_SHA": "", "GITHUB_EVENT_NAME": "push"}, root
                )
            self.assertFalse((root / "outputs").exists())
            self.assertFalse((root / "summary").exists())

    def test_required_entry_points_import_only_the_standard_library(self) -> None:
        # The required scope and gate jobs run on a bare runner Python.
        loaded = subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                (
                    "import sys, scripts.ci.checks; "
                    "print(*sorted(m for m in sys.modules if m.startswith('scripts')))"
                ),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        self.assertIn("scripts.ci.checks", loaded)
        for module in loaded:
            self.assertTrue(
                module in {"scripts", "scripts.ci", "scripts.common"}
                or module.startswith("scripts.ci."),
                module,
            )
