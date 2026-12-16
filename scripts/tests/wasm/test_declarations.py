import re
import unittest

from scripts.common import ROOT, label_manifest, serde_label

DECLARATIONS = ROOT / "bindings" / "wasm" / "js" / "index.d.mts"
# Serde names of each TypeScript label alias, keyed by manifest entry.
ALIASES = {
    "segment_kind": "SegmentKind",
    "issue_category": "IssueCategory",
    "fallback_class": "FallbackClass",
    "fallback_reason": "FallbackReason",
    "fallback_strategy": "FallbackStrategy",
    "limit_kind": "LimitKind",
    "error_code": "ErrorCode",
}
WASM_ONLY_CODES = ["InvalidOptions"]


def declared_labels(source: str, name: str) -> list[str]:
    match = re.search(rf"export type {name} =(.*?);", source, re.DOTALL)
    if match is None:
        raise AssertionError(f"{name} is not declared")
    return re.findall(r'"([^"]+)"', match.group(1))


class TypeScriptLabelTests(unittest.TestCase):
    def test_label_aliases_match_the_core_manifest(self) -> None:
        source = DECLARATIONS.read_text(encoding="utf-8")
        manifest = label_manifest()
        self.assertEqual(manifest.keys(), ALIASES.keys())
        for key, name in ALIASES.items():
            expected = [serde_label(label) for label in manifest[key]]
            if key == "error_code":
                expected = WASM_ONLY_CODES + expected
            with self.subTest(name=name):
                self.assertCountEqual(declared_labels(source, name), expected)


if __name__ == "__main__":
    unittest.main()
