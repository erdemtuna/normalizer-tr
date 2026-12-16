"""Checked comparisons are informational only for validated equivalent work."""

import json
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import patch

from scripts.common import ROOT
from scripts.performance.baseline import PRE_V2_BASE_SHA, V2_REFERENCE_SHA
from scripts.performance.compare import comparison_basis, main, preflight
from scripts.tests.performance.fixtures import ReportTestCase


class PerformanceSourceTests(ReportTestCase):
    def run_sampler(self, args: list[str], *, base_sha: str, **_kwargs: object) -> None:
        value = self.report()
        value["source_sha"] = base_sha if args[0] == "base-bin" else "head-A"
        Path(args[-1]).write_text(json.dumps(value), encoding="utf-8")

    def run_main(
        self,
        root: Path,
        *,
        drift: bool = False,
        base_sha: str = "base-A",
        requested_sha: str | None = None,
    ) -> Path:
        root = root.resolve()
        base, head, output = root / "base", root / "head", root / "report"
        revisions = {base: base_sha, head: "head-A", ROOT: "tooling-A"}
        arguments = [
            "compare",
            "--base",
            str(base),
            "--head",
            str(head),
            "--output",
            str(output),
        ]
        capture_roots: tuple[Path, ...] = (base, head, ROOT)
        if requested_sha is not None:
            requested = root / "requested-base"
            revisions[requested] = requested_sha
            arguments += ["--requested-base", str(requested)]
            capture_roots += (requested,)
        with (
            patch(
                "sys.argv",
                arguments,
            ),
            patch(
                "scripts.performance.compare.source_revisions", return_value=revisions
            ) as capture,
            patch("scripts.performance.compare.preflight", return_value=self.catalog),
            patch("scripts.performance.compare.run_comparison", return_value=[]),
            patch(
                "scripts.performance.compare.build_sampler",
                side_effect=["base-bin", "head-bin"],
            ),
            patch(
                "scripts.performance.compare.subprocess.run",
                side_effect=partial(self.run_sampler, base_sha=base_sha),
            ) as sampler,
            patch(
                "scripts.performance.compare.subprocess.check_output",
                return_value="compiler",
            ),
            patch("scripts.performance.compare.corpus_hash", return_value="corpus"),
            patch(
                "scripts.performance.compare.check_source_revisions",
                side_effect=RuntimeError("revision changed") if drift else None,
            ) as check,
        ):
            main()
        capture.assert_called_once_with(*capture_roots)
        check.assert_called_once_with(revisions)
        self.assertEqual(
            [call.args[0][0] for call in sampler.call_args_list],
            ["base-bin", "head-bin", "head-bin", "base-bin", "base-bin", "head-bin"],
        )
        return output

    def test_revision_capture_and_serial_alternating_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = self.run_main(Path(directory))
            value = json.loads((output / "comparison.json").read_text())
            self.assertEqual(value["base_sha"], "base-A")
            self.assertEqual(value["tooling_sha"], "tooling-A")
            self.assertEqual(value["schema_version"], 2)
            self.assertEqual(value["comparison_basis"]["kind"], "requested-base")
            summary = (output / "summary.md").read_text()
            self.assertIn("recognition", summary)
            self.assertIn("Base work | Head work", summary)
            self.assertIn("result (complete) | result (complete)", summary)

    def test_migration_reports_actual_and_measured_bases_without_skipping_calls(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = self.run_main(
                Path(directory),
                base_sha=V2_REFERENCE_SHA,
                requested_sha=PRE_V2_BASE_SHA,
            )
            value = json.loads((output / "comparison.json").read_text())
            self.assertEqual(
                value["comparison_basis"],
                comparison_basis(PRE_V2_BASE_SHA, V2_REFERENCE_SHA),
            )
            summary = (output / "summary.md").read_text()
            self.assertIn(PRE_V2_BASE_SHA, summary)
            self.assertIn(V2_REFERENCE_SHA, summary)
            self.assertIn("not the literal PR base", summary)
            self.assertEqual(len(value["repetitions"]), 3)

    def test_unapproved_substitution_and_requested_source_drift_fail(self) -> None:
        for base_sha, drift, message in (
            ("other-reference", False, "unapproved"),
            (V2_REFERENCE_SHA, True, "revision changed"),
        ):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaisesRegex(RuntimeError, message):
                    self.run_main(
                        root,
                        drift=drift,
                        base_sha=base_sha,
                        requested_sha=PRE_V2_BASE_SHA,
                    )
                self.assertFalse((root / "report" / "comparison.json").exists())

    def test_failed_work_labels_remain_visible_in_markdown(self) -> None:
        value = self.report()
        value["reviewed_recognition_scaling"]["scaling"][0]["outcome"] = {
            "error": "LimitExceeded",
            "limit": "Result",
        }
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(self, "report", return_value=value),
        ):
            output = self.run_main(Path(directory))
            summary = (output / "summary.md").read_text()
            self.assertIn(
                "error: LimitExceeded (Result) | error: LimitExceeded (Result)",
                summary,
            )
            self.assertIn("failed work, not successful throughput", summary)

    def test_source_drift_cannot_publish_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "revision changed"):
                self.run_main(root, drift=True)
            self.assertFalse((root / "report" / "comparison.json").exists())

    def test_old_baseline_fails_before_building(self) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(RuntimeError, "workload_inventory"),
        ):
            preflight(Path(directory), ROOT)

    def test_dirty_sources_fail_before_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "sys.argv",
                    ["compare", "--base", directory, "--output", str(output)],
                ),
                patch(
                    "scripts.performance.compare.source_revisions",
                    side_effect=RuntimeError("clean tracked sources"),
                ),
                patch("scripts.performance.compare.build_sampler") as build,
                self.assertRaisesRegex(RuntimeError, "clean tracked"),
            ):
                main()
            build.assert_not_called()
            self.assertFalse(output.exists())

    def test_build_failure_cannot_publish_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            output = root / "report"
            with (
                patch(
                    "sys.argv",
                    ["compare", "--base", str(root), "--output", str(output)],
                ),
                patch(
                    "scripts.performance.compare.source_revisions",
                    return_value={root: "base", ROOT: "head"},
                ),
                patch(
                    "scripts.performance.compare.preflight", return_value=self.catalog
                ),
                patch("scripts.performance.compare.run_comparison", return_value=[]),
                patch(
                    "scripts.performance.compare.build_sampler",
                    side_effect=RuntimeError("build failed"),
                ),
                patch("scripts.performance.compare.corpus_hash", return_value="corpus"),
                self.assertRaisesRegex(RuntimeError, "build failed"),
            ):
                main()
            self.assertFalse((output / "comparison.json").exists())
            self.assertFalse((output / "summary.md").exists())
