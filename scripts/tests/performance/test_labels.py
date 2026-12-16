import unittest

from scripts.performance.outcomes import (
    CATEGORIES,
    CLASSES,
    KINDS,
    NATIVE_LIMITS,
    NATIVE_PLAIN_ERRORS,
    PYTHON_ERRORS,
    PYTHON_LABELS,
    PYTHON_LIMITS,
    REASONS,
    STRATEGIES,
)
from scripts.tests.labels import label_manifest, serde_label


class OutcomeLabelTests(unittest.TestCase):
    def test_hand_copied_labels_match_the_core_manifest(self) -> None:
        manifest = label_manifest()
        for key, native in (
            ("segment_kind", KINDS),
            ("issue_category", CATEGORIES),
            ("fallback_class", CLASSES),
            ("fallback_reason", REASONS),
            ("fallback_strategy", STRATEGIES),
        ):
            with self.subTest(key=key):
                self.assertEqual(list(native), [serde_label(x) for x in manifest[key]])
                self.assertEqual(list(PYTHON_LABELS[native]), manifest[key])
        self.assertEqual(list(PYTHON_LIMITS), manifest["limit_kind"])
        self.assertEqual(
            list(NATIVE_LIMITS), [serde_label(x) for x in manifest["limit_kind"]]
        )

    def test_admitted_measurement_errors_are_known_codes(self) -> None:
        # Measurements admit only a subset; internal faults must never validate.
        codes = label_manifest()["error_code"]
        self.assertLessEqual(set(PYTHON_ERRORS), set(codes))
        self.assertLessEqual(
            set(NATIVE_PLAIN_ERRORS), {serde_label(code) for code in codes}
        )
        self.assertNotIn("internal", PYTHON_ERRORS)


if __name__ == "__main__":
    unittest.main()
