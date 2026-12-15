import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.ci.checks import main
from scripts.common import ROOT
from scripts.performance.compare import PRE_V2_BASE_SHA, V2_REFERENCE_SHA


class CiTests(unittest.TestCase):
    def test_performance_reference_output_is_explicit(self) -> None:
        for pr_base, requested, expected in (
            (PRE_V2_BASE_SHA, "", V2_REFERENCE_SHA),
            ("other-base", "ignored", "other-base"),
            ("", PRE_V2_BASE_SHA, PRE_V2_BASE_SHA),
            ("", "v0.7.0", "v0.7.0"),
        ):
            with (
                self.subTest(pr_base=pr_base, requested=requested),
                tempfile.TemporaryDirectory() as directory,
            ):
                output = Path(directory) / "outputs"
                with (
                    patch("sys.argv", ["ci-checks", "performance-reference"]),
                    patch.dict(
                        "os.environ",
                        {
                            "PR_BASE_SHA": pr_base,
                            "REQUESTED_BASE_REF": requested,
                            "GITHUB_OUTPUT": str(output),
                        },
                    ),
                ):
                    main()
                self.assertEqual(output.read_text(), f"reference={expected}\n")

    def test_missing_performance_reference_cannot_emit_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "outputs"
            with (
                patch("sys.argv", ["ci-checks", "performance-reference"]),
                patch.dict(
                    "os.environ",
                    {
                        "PR_BASE_SHA": "",
                        "REQUESTED_BASE_REF": "",
                        "GITHUB_OUTPUT": str(output),
                    },
                ),
                self.assertRaisesRegex(RuntimeError, "exact base ref"),
            ):
                main()
            self.assertFalse(output.exists())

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
