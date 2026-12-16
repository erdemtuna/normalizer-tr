"""Checked comparisons are informational only for validated equivalent work."""

import copy
from pathlib import Path
from unittest.mock import patch

from scripts.performance.baseline import (
    PRE_V2_BASE_SHA,
    V2_REFERENCE_SHA,
    Baseline,
    select_reference,
)
from scripts.performance.compare import comparison_basis
from scripts.performance.comparison import compare
from scripts.performance.report import validate_timing
from scripts.tests.performance.fixtures import CONTRACT, ReportTestCase, timing


class PerformanceTests(ReportTestCase):
    def test_appended_policy_fixtures_are_admitted_against_their_own_source(
        self,
    ) -> None:
        base_root, head_root = Path("base"), Path("head")
        before = self.report()
        expanded = [
            *CONTRACT,
            {"id": "added", "text": "new", "class": "quantity", "expected": "new"},
        ]
        with patch("scripts.tests.performance.fixtures.CONTRACT", expanded):
            after = self.report()
        with patch(
            "scripts.performance.native.policy_contract_fixture",
            side_effect=lambda root: (CONTRACT if root == base_root else expanded, []),
        ):
            compared = compare(
                before,
                after,
                same_inputs=True,
                base_root=base_root,
                head_root=head_root,
            )
            with self.assertRaisesRegex(RuntimeError, "frozen fixtures"):
                compare(before, after, same_inputs=True)
        self.assertTrue(all(row["comparable"] for row in compared["primary"]))
        self.assertTrue(all(row["comparable"] for row in compared["scaling"]))
        self.assertTrue(
            all(not row["comparable"] for row in compared["policy_contract"])
        )

    def test_only_the_known_pr_transition_selects_a_frozen_reference(self) -> None:
        pr_base, release = "a" * 40, "b" * 40
        self.assertEqual(
            select_reference(PRE_V2_BASE_SHA, ""),
            Baseline(PRE_V2_BASE_SHA, V2_REFERENCE_SHA),
        )
        self.assertEqual(select_reference(pr_base, release), Baseline(pr_base, pr_base))
        self.assertEqual(select_reference("", release), Baseline(release, release))
        self.assertEqual(
            select_reference("", PRE_V2_BASE_SHA),
            Baseline(PRE_V2_BASE_SHA, PRE_V2_BASE_SHA),
        )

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
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                select_reference("", value)
            with self.subTest(pr_base=value), self.assertRaises(RuntimeError):
                select_reference(value, "")

    def test_reference_substitution_requires_the_exact_approved_source_pair(
        self,
    ) -> None:
        basis = comparison_basis(PRE_V2_BASE_SHA, V2_REFERENCE_SHA)
        self.assertEqual(basis["kind"], "v2-instrumented-reference")
        self.assertEqual(basis["requested_base_sha"], PRE_V2_BASE_SHA)
        self.assertEqual(basis["measurement_base_sha"], V2_REFERENCE_SHA)
        self.assertIn("not the literal PR base", basis["explanation"])
        self.assertEqual(comparison_basis("base", "base")["kind"], "requested-base")
        for requested, measured in (
            ("other", V2_REFERENCE_SHA),
            (PRE_V2_BASE_SHA, "other"),
        ):
            with (
                self.subTest(requested=requested),
                self.assertRaisesRegex(RuntimeError, "unapproved"),
            ):
                comparison_basis(requested, measured)

    def test_long_work_labels_preserve_result_completeness(self) -> None:
        for complete in (True, False):
            before = self.report()
            result = before["reviewed_recognition_scaling"]["scaling"][0]["outcome"][
                "result"
            ]
            result["complete"] = complete
            if not complete:
                result["issues"] = [
                    {
                        "range": {"start": 0, "end": 1024},
                        "category": "Ambiguous",
                        "explanation": "unresolved work",
                    }
                ]
            with self.subTest(complete=complete):
                row = compare(before, copy.deepcopy(before), same_inputs=True)[
                    "scaling"
                ][0]
                expected = {"kind": "result", "complete": complete}
                self.assertEqual(row["base_outcome"], expected)
                self.assertEqual(row["head_outcome"], expected)
                self.assertTrue(row["comparable"])

    def test_equal_failed_work_keeps_ratios_and_error_labels(self) -> None:
        for outcome in (
            {"error": "LimitExceeded", "limit": "Result"},
            {"error": "InvalidHint"},
        ):
            before, after = self.report(), self.report()
            for value in (before, after):
                value["reviewed_recognition_scaling"]["scaling"][0]["outcome"] = outcome
            timing = after["reviewed_recognition_scaling"]["scaling"][0]["timing"]
            for key in ("p50_ns", "p95_ns", "p99_ns", "max_ns"):
                timing[key] //= 2
            with self.subTest(outcome=outcome):
                row = compare(before, after, same_inputs=True)["scaling"][0]
                self.assertEqual(row["base_outcome"], {"kind": "error", **outcome})
                self.assertEqual(row["head_outcome"], row["base_outcome"])
                self.assertTrue(row["comparable"])
                self.assertEqual(row["p95_ratio"], 0.5)
                self.assertIsNone(row["reason"])

    def test_success_to_error_keeps_work_labels_without_a_ratio(self) -> None:
        before, after = self.report(), self.report()
        after["reviewed_recognition_scaling"]["scaling"][0]["outcome"] = {
            "error": "LimitExceeded",
            "limit": "Result",
        }
        row = compare(before, after, same_inputs=True)["scaling"][0]
        self.assertEqual(row["base_outcome"], {"kind": "result", "complete": True})
        self.assertEqual(
            row["head_outcome"],
            {"kind": "error", "error": "LimitExceeded", "limit": "Result"},
        )
        self.assertFalse(row["comparable"])
        self.assertIsNone(row["p95_ratio"])
        self.assertEqual(row["reason"], "semantic outcome changed")

    def test_shared_invalid_utf8_output_cannot_acquire_a_ratio(self) -> None:
        before, after = self.report(), self.report()
        for value in (before, after):
            row = value["reviewed_recognition_scaling"]["scaling"][0]
            row["input_fingerprint"]["text"] = "a" * 1022 + "ö"
            result = row["outcome"]["result"]
            result["segments"] = [
                {
                    "range": {"start": 0, "end": 1023},
                    "kind": "Verbatim",
                    "text": "x" * 1023,
                    "rule_id": "text.verbatim",
                },
                {
                    "range": {"start": 1023, "end": 1024},
                    "kind": "Verbatim",
                    "text": "x",
                    "rule_id": "text.verbatim",
                },
            ]
        with self.assertRaisesRegex(RuntimeError, "UTF-8 scalar"):
            compare(before, after, same_inputs=True)

    def test_expanded_outcome_only_changes_block_policy_cohort_ratios(self) -> None:
        for field in ("text", "ranges", "issues", "fallbacks", "medium-rule"):
            before, after = self.report(), self.report()
            snapshots = after["expanded_coverage_measurement"]["snapshots"]
            key = (
                "medium:example:preserve"
                if field == "medium-rule"
                else "short:example:preserve"
            )
            result = snapshots[key]["result"]
            if field == "medium-rule":
                result["segments"][0]["rule_id"] = "changed.medium.rule"
            elif field == "text":
                result["normalized_text"] = "new"
                result["segments"][0]["text"] = "new"
            elif field == "ranges":
                result["segments"] = [
                    {
                        "range": {"start": 0, "end": 2},
                        "kind": "Verbatim",
                        "text": "te",
                        "rule_id": "text.verbatim",
                    },
                    {
                        "range": {"start": 2, "end": 4},
                        "kind": "Verbatim",
                        "text": "xt",
                        "rule_id": "text.verbatim",
                    },
                ]
            elif field == "issues":
                result["issues"] = [
                    {
                        "range": {"start": 0, "end": 4},
                        "category": "Ambiguous",
                        "explanation": "changed",
                    }
                ]
                result["complete"] = False
            else:
                result["fallbacks"] = [
                    {
                        "range": {"start": 0, "end": 4},
                        "attempted_class": "Expression",
                        "reason": "UnsupportedForm",
                        "original_category": None,
                        "strategy": "Literal",
                    }
                ]
                result["fallback_used"] = True
            with self.subTest(field=field):
                compared = compare(before, after, same_inputs=True)
                self.assertTrue(
                    all(
                        not row["comparable"] and row["p95_ratio"] is None
                        for row in compared["policy_contract"]
                    )
                )

    def test_build_identity_only_does_not_change_semantic_work(self) -> None:
        before, after = self.report(), self.report()

        def change(value: object) -> None:
            if isinstance(value, dict):
                if "normalizer_id" in value:
                    value["normalizer_id"] = "new"
                for item in value.values():
                    change(item)
            elif isinstance(value, list):
                for item in value:
                    change(item)

        change(after)
        compared = compare(before, after, same_inputs=True)
        self.assertTrue(compared["scaling"][0]["comparable"])
        self.assertTrue(
            all(
                row["comparable"] and row["p95_ratio"] == 1
                for row in compared["policy_contract"]
            )
        )

    def test_diagnostics_ranges_and_rule_changes_block_ratios(self) -> None:
        for field in ("issues", "fallbacks", "rule", "partition"):
            before, after = self.report(), self.report()
            result = after["reviewed_recognition_scaling"]["scaling"][0]["outcome"][
                "result"
            ]
            if field == "issues":
                result["issues"] = [
                    {
                        "range": {"start": 0, "end": 1024},
                        "category": "Ambiguous",
                        "explanation": "changed",
                    }
                ]
                result["complete"] = False
            elif field == "fallbacks":
                result["fallbacks"] = [
                    {
                        "range": {"start": 0, "end": 1024},
                        "attempted_class": "Symbol",
                        "reason": "UnhandledSymbol",
                        "original_category": None,
                        "strategy": "Literal",
                    }
                ]
                result["fallback_used"] = True
            elif field == "rule":
                result["segments"][0]["rule_id"] = "changed.rule"
            else:
                result["segments"] = [
                    {
                        "range": {"start": 0, "end": 512},
                        "kind": "Verbatim",
                        "text": "x" * 512,
                        "rule_id": "text.verbatim",
                    },
                    {
                        "range": {"start": 512, "end": 1024},
                        "kind": "Verbatim",
                        "text": "x" * 512,
                        "rule_id": "text.verbatim",
                    },
                ]
            with self.subTest(field=field):
                row = compare(before, after, same_inputs=True)["scaling"][0]
                self.assertIsNone(row["p95_ratio"])
                self.assertEqual(row["reason"], "semantic outcome changed")

    def test_slower_valid_result_is_informational(self) -> None:
        after = self.report()
        after["cohorts"]["short"] = timing(10000)
        self.assertEqual(
            next(
                row
                for row in compare(self.report(), after, same_inputs=True)["primary"]
                if row["cohort"] == "short"
            )["p95_ratio"],
            100,
        )

    def test_changed_work_is_not_a_speedup(self) -> None:
        after = self.report()
        after["snapshots"]["short-case:preserve"]["result"]["normalized_text"] = (
            "changed"
        )
        after["snapshots"]["short-case:preserve"]["result"]["segments"][0]["text"] = (
            "changed"
        )
        self.assertIsNone(
            compare(self.report(), after, same_inputs=True)["primary"][0]["p95_ratio"]
        )
        self.assertIsNone(
            compare(self.report(), self.report(), same_inputs=False)["primary"][0][
                "p95_ratio"
            ]
        )
        after = self.report()
        after["expanded_coverage_measurement"]["input_cases"][0]["expected"] = (
            "changed golden"
        )
        self.assertIsNone(
            compare(self.report(), after, same_inputs=True)["policy_contract"][0][
                "p95_ratio"
            ]
        )
        after = self.report()
        after["method"] = {}
        with self.assertRaisesRegex(RuntimeError, "methods differ"):
            compare(self.report(), after, same_inputs=True)

    def test_invalid_timing_fails(self) -> None:
        for changes in (
            {"count": 0},
            {"count": 9999},
            {"p95_ns": 0},
            {"p95_ns": 50},
            {"max_ns": float("inf")},
            {"count": True},
        ):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                validate_timing({**timing(), **changes}, 10000)

    def test_duplicates_missing_and_shared_omissions_fail(self) -> None:
        for location in ("base", "head", "both"):
            for duplicate in (False, True):
                before, after = self.report(), self.report()
                for name, value in (("base", before), ("head", after)):
                    if location in (name, "both"):
                        rows = value["reviewed_recognition_scaling"]["scaling"]
                        rows.append(
                            copy.deepcopy(rows[0])
                        ) if duplicate else rows.clear()
                with (
                    self.subTest(location=location, duplicate=duplicate),
                    self.assertRaises(RuntimeError),
                ):
                    compare(before, after, same_inputs=True)

    def test_identity_and_changed_limit_kind_are_not_comparable(self) -> None:
        before, after = self.report(), self.report()
        after["reviewed_recognition_scaling"]["scaling"][0]["input_fingerprint"][
            "text"
        ] = "z" * 1024
        row = compare(before, after, same_inputs=True)["scaling"][0]
        self.assertIsNone(row["p95_ratio"])
        self.assertEqual(row["reason"], "input/options changed")
        before, after = self.report(), self.report()
        before["reviewed_recognition_scaling"]["scaling"][0]["outcome"] = {
            "error": "LimitExceeded",
            "limit": "Candidates",
        }
        after["reviewed_recognition_scaling"]["scaling"][0]["outcome"] = {
            "error": "LimitExceeded",
            "limit": "Result",
        }
        row = compare(before, after, same_inputs=True)["scaling"][0]
        self.assertIsNone(row["p95_ratio"])
        self.assertEqual(row["base_outcome"]["limit"], "Candidates")
        self.assertEqual(row["head_outcome"]["limit"], "Result")

    def test_empty_outcomes_old_versions_and_absent_identity_fail(self) -> None:
        for change in ("outcome", "input", "version", "count"):
            after = self.report()
            row = after["reviewed_recognition_scaling"]["scaling"][0]
            if change == "outcome":
                row["outcome"] = {}
            if change == "input":
                del row["input_fingerprint"]
            if change == "version":
                after["schema_version"] = 1
            if change == "count":
                row["timing"]["count"] = 99
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                compare(self.report(), after, same_inputs=True)

    def test_every_long_section_is_compared(self) -> None:
        for section, suite in (
            ("large", "large"),
            ("limit_diagnostics", "limits"),
            ("supplementary_scaling", "scanner"),
        ):
            self.catalog["native"][0]["suite"] = suite
            self.required.clear()
            self.required.add((suite, "phone", 1024, "preserve"))
            before, after = self.report(), self.report()
            for value in (before, after):
                value[section] = value["reviewed_recognition_scaling"]["scaling"]
                value[section][0]["suite"] = suite
                value["reviewed_recognition_scaling"]["scaling"] = []
            self.assertEqual(
                compare(before, after, same_inputs=True)["scaling"][0]["p95_ratio"], 1
            )
