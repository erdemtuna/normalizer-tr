"""The behavior report must expose differences without inventing approvals."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import ROOT
from scripts.verification.contracts import (
    ContractChange,
    ProbeRow,
    compare,
    require_recorded_behavior_changes,
    run_comparison,
)


def changelog(behavior: str | None) -> str:
    section = "" if behavior is None else f"### Behavior changes\n\n{behavior}\n\n"
    return (
        "# Changelog\n\n## Unreleased\n\n"
        f"{section}### Rust API\n\n- Unrelated.\n\n"
        "## 0.10.0 - 2026-12-11\n\n### Behavior changes\n\n- Released.\n"
    )


def rows() -> list[ProbeRow]:
    return [
        {
            "id": "quantity",
            "policy": policy,
            "outcome": {
                "result": {
                    "normalizer_id": "normalizer-tr/0.7.0",
                    "normalized_text": "spoken",
                    "complete": True,
                    "segments": [{"range": {"start": 0, "end": 4}}],
                    "issues": [],
                }
            },
        }
        for policy in ("preserve", "reject", "fallback")
    ]


class ComparisonTests(unittest.TestCase):
    def test_identity_is_provenance_not_changed_behavior(self) -> None:
        before = rows()
        after = copy.deepcopy(before)
        after[0]["outcome"]["result"]["normalizer_id"] = "normalizer-tr/0.8.0"
        self.assertEqual(compare(before, after), [])
        self.assertIn("normalizer_id", before[0]["outcome"]["result"])

    def test_text_range_and_diagnostic_changes_are_visible(self) -> None:
        for field, value in (
            ("normalized_text", "different"),
            ("segments", [{"range": {"start": 0, "end": 3}}]),
            ("issues", [{"category": "Ambiguous"}]),
            ("complete", False),
        ):
            with self.subTest(field=field):
                after = rows()
                after[0]["outcome"]["result"][field] = value
                change = compare(rows(), after)
                self.assertEqual(len(change), 1)
                self.assertEqual(change[0]["policy"], "preserve")
                self.assertEqual(change[0]["after"]["result"][field], value)

    def test_structured_errors_are_compared(self) -> None:
        after = rows()
        after[1]["outcome"] = {"error": "LimitExceeded", "limit": "Candidates"}
        self.assertEqual(compare(rows(), after)[0]["after"], after[1]["outcome"])

    def test_missing_duplicate_or_unknown_policies_fail(self) -> None:
        for broken in ([], rows()[:2], rows() + rows()[:1]):
            with self.subTest(rows=broken), self.assertRaises(RuntimeError):
                compare(rows(), broken)
        broken = rows()
        broken[0]["policy"] = "unknown"
        with self.assertRaises(RuntimeError):
            compare(rows(), broken)
        broken = rows()
        for row in broken:
            row["id"] = "different-input"
        with self.assertRaisesRegex(RuntimeError, "same cases"):
            compare(rows(), broken)

    def test_requested_coverage_rejects_shared_omissions_and_extra_cases(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "coverage differs"):
            compare(rows(), rows(), {"quantity", "omitted"})
        with self.assertRaisesRegex(RuntimeError, "coverage differs"):
            compare(rows(), rows(), {"different"})
        complete = rows()
        for row in rows():
            row["id"] = "second"
            complete.append(row)
        self.assertEqual(compare(complete, complete, {"quantity", "second"}), [])


class RecordedBehaviorTests(unittest.TestCase):
    def text_change(self) -> list[ContractChange]:
        after = rows()
        for row in after[:2]:
            row["outcome"]["result"]["normalized_text"] = "different"
        return compare(rows(), after)

    def test_changed_outcomes_require_a_new_behavior_entry(self) -> None:
        for base, head in (
            (changelog(None), changelog(None)),
            (changelog("- Earlier."), changelog("- Earlier.")),
            (changelog(None), changelog("")),
        ):
            with (
                self.subTest(head=head),
                self.assertRaisesRegex(
                    RuntimeError, r"2 public outcomes changed across 1 inputs"
                ) as raised,
            ):
                require_recorded_behavior_changes(base, head, self.text_change())
            self.assertIn("quantity: preserve, reject", str(raised.exception))

    def test_misspelled_behavior_heading_is_named_in_the_failure(self) -> None:
        head = changelog(None).replace(
            "### Rust API", "### Behaviour changes\n\n- `5 kg`...\n\n### Rust API"
        )
        with self.assertRaisesRegex(
            RuntimeError, r"Rename '### Behaviour changes' to '### Behavior changes'"
        ):
            require_recorded_behavior_changes(changelog(None), head, self.text_change())

    def test_new_or_extended_behavior_entry_satisfies_the_check(self) -> None:
        reverted = changelog("- Unreleased change.")
        require_recorded_behavior_changes(reverted, changelog(None), self.text_change())
        require_recorded_behavior_changes(reverted, changelog(""), self.text_change())
        for base in (changelog(None), changelog("- Earlier.")):
            with self.subTest(base=base):
                require_recorded_behavior_changes(
                    base,
                    changelog("- Earlier.\n- `5 kg` now reads..."),
                    self.text_change(),
                )

    def test_fixed_internal_errors_and_panics_are_the_patch_exception(self) -> None:
        for error in ("Internal", "Panic"):
            before = rows()
            before[0]["outcome"] = {"error": error}
            before[1]["outcome"] = {"error": error}
            after = rows()
            after[1]["outcome"] = {"error": "Unresolved", "issues": []}
            with self.subTest(error=error):
                changes = compare(before, after)
                self.assertEqual(len(changes), 2)
                require_recorded_behavior_changes(
                    changelog(None), changelog(None), changes
                )
        for regressed in ({"error": "Internal"}, {"error": "Panic"}):
            after = rows()
            after[0]["outcome"] = regressed
            with (
                self.subTest(regressed=regressed),
                self.assertRaisesRegex(RuntimeError, "quantity: preserve"),
            ):
                require_recorded_behavior_changes(
                    changelog(None), changelog(None), compare(rows(), after)
                )
        unresolved = rows()
        unresolved[1]["outcome"] = {"error": "Unresolved", "issues": []}
        with self.assertRaisesRegex(RuntimeError, "quantity: reject"):
            require_recorded_behavior_changes(
                changelog(None), changelog(None), compare(unresolved, rows())
            )

    def test_head_panics_fail_the_comparison_after_writing_evidence(self) -> None:
        panicked = rows()
        panicked[2]["outcome"] = {"error": "Panic"}
        base, head = Path("base"), Path("head")
        for before in (rows(), copy.deepcopy(panicked)):
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "report"
                with (
                    self.subTest(base_panicked=before == panicked),
                    patch(
                        "scripts.verification.contracts.source_revisions",
                        return_value={base: "b", head: "h", ROOT: "t"},
                    ),
                    patch(
                        "scripts.verification.contracts.inputs",
                        return_value=[{"id": "quantity"}],
                    ),
                    patch(
                        "scripts.verification.contracts.probe",
                        side_effect=[before, copy.deepcopy(panicked)],
                    ),
                    patch("scripts.verification.contracts.check_source_revisions"),
                    self.assertRaisesRegex(RuntimeError, "head panicked on 1"),
                ):
                    run_comparison(base, head, output)
                summary = (output / "summary.md").read_text(encoding="utf-8")
                self.assertIn("- quantity:fallback", summary)
                self.assertTrue((output / "comparison.json").exists())

    def test_explanation_text_is_not_a_versioned_change(self) -> None:
        before, after = rows(), rows()
        for outcomes, text in ((before, "old"), (after, "new")):
            outcomes[0]["outcome"]["result"]["issues"] = [
                {"category": "Ambiguous", "explanation": text}
            ]
            outcomes[1]["outcome"] = {
                "error": "Unresolved",
                "issues": [{"category": "Ambiguous", "explanation": text}],
            }
        changes = compare(before, after)
        self.assertEqual(len(changes), 2)
        require_recorded_behavior_changes(changelog(None), changelog(None), changes)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "scripts.verification.contracts.source_revisions",
                    return_value={Path("base"): "b", Path("head"): "h", ROOT: "t"},
                ),
                patch(
                    "scripts.verification.contracts.inputs",
                    return_value=[{"id": "quantity"}],
                ),
                patch(
                    "scripts.verification.contracts.probe", side_effect=[before, after]
                ),
                patch("scripts.verification.contracts.check_source_revisions"),
            ):
                run_comparison(Path("base"), Path("head"), output)
            summary = (output / "summary.md").read_text(encoding="utf-8")
        self.assertIn("0 change versioned fields", summary)
        self.assertIn("| quantity | preserve | no | result.issues |", summary)
        after[0]["outcome"]["result"]["issues"][0]["category"] = "Unsupported"
        with self.assertRaisesRegex(RuntimeError, "quantity: preserve"):
            require_recorded_behavior_changes(
                changelog(None), changelog(None), compare(before, after)
            )

    def test_fixture_added_for_existing_behavior_needs_no_entry(self) -> None:
        added = [{**row, "id": "head:added"} for row in rows()]
        base, head = Path("base"), Path("head")
        revisions = {base: "base-A", head: "head-A", ROOT: "tooling-A"}
        with (
            tempfile.TemporaryDirectory() as directory,
            patch(
                "scripts.verification.contracts.source_revisions",
                return_value=revisions,
            ),
            patch(
                "scripts.verification.contracts.inputs",
                return_value=[{"id": "quantity"}, {"id": "head:added"}],
            ),
            patch(
                "scripts.verification.contracts.probe",
                side_effect=[rows() + added, rows() + added],
            ),
            patch("scripts.verification.contracts.check_source_revisions"),
        ):
            changes = run_comparison(base, head, Path(directory) / "report")
        self.assertEqual(changes, [])
        require_recorded_behavior_changes(changelog(None), changelog(None), changes)


class ComparisonSourceTests(unittest.TestCase):
    def test_entry_revisions_are_recorded_and_checked_before_success(self) -> None:
        base, head = Path("base"), Path("head")
        revisions = {base: "base-A", head: "head-A", ROOT: "tooling-A"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "scripts.verification.contracts.source_revisions",
                    return_value=revisions,
                ) as capture,
                patch(
                    "scripts.verification.contracts.inputs",
                    return_value=[{"id": "quantity", "text": "5 kg"}],
                ),
                patch(
                    "scripts.verification.contracts.probe", side_effect=[rows(), rows()]
                ),
                patch("scripts.verification.contracts.check_source_revisions") as check,
            ):
                run_comparison(base, head, output)
            capture.assert_called_once_with(base, head, ROOT)
            check.assert_called_once_with(revisions)
            result = json.loads((output / "comparison.json").read_text())
            self.assertEqual(
                {key: result[key] for key in ("base_sha", "head_sha", "tooling_sha")},
                {
                    "base_sha": "base-A",
                    "head_sha": "head-A",
                    "tooling_sha": "tooling-A",
                },
            )

    def test_source_drift_prevents_success_report(self) -> None:
        base, head = Path("base"), Path("head")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "scripts.verification.contracts.source_revisions",
                    return_value={base: "base-A", head: "head-A", ROOT: "tooling-A"},
                ),
                patch(
                    "scripts.verification.contracts.inputs",
                    return_value=[{"id": "quantity", "text": "5 kg"}],
                ),
                patch(
                    "scripts.verification.contracts.probe", side_effect=[rows(), rows()]
                ),
                patch(
                    "scripts.verification.contracts.check_source_revisions",
                    side_effect=RuntimeError(
                        "source revision changed during comparison"
                    ),
                ),
                self.assertRaisesRegex(RuntimeError, "revision changed"),
            ):
                run_comparison(base, head, output)
            self.assertFalse((output / "comparison.json").exists())
            self.assertFalse((output / "summary.md").exists())

    def test_dirty_sources_fail_before_probing_or_creating_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "scripts.verification.contracts.source_revisions",
                    side_effect=RuntimeError(
                        "comparison requires clean tracked sources"
                    ),
                ),
                patch("scripts.verification.contracts.probe") as probe,
                self.assertRaisesRegex(RuntimeError, "clean tracked"),
            ):
                run_comparison(Path("base"), Path("head"), output)
            probe.assert_not_called()
            self.assertFalse(output.exists())

    def test_mutually_incomplete_probes_cannot_report_full_requested_coverage(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with (
                patch(
                    "scripts.verification.contracts.source_revisions", return_value={}
                ),
                patch(
                    "scripts.verification.contracts.inputs",
                    return_value=[{"id": "quantity"}, {"id": "omitted"}],
                ),
                patch(
                    "scripts.verification.contracts.probe", side_effect=[rows(), rows()]
                ),
                self.assertRaisesRegex(RuntimeError, "coverage differs"),
            ):
                run_comparison(Path("base"), Path("head"), output)
            self.assertFalse((output / "comparison.json").exists())


if __name__ == "__main__":
    unittest.main()
