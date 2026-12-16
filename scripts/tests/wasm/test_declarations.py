import re
import unittest

from scripts.common import ROOT
from scripts.tests.labels import label_manifest, serde_label

DECLARATIONS = ROOT / "bindings" / "wasm" / "js" / "index.d.mts"
WIRE = ROOT / "bindings" / "wasm" / "src" / "lib.rs"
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


def wire_codes(source: str) -> list[str]:
    """Variant names of the WASM `Failure` enum, which become the `code` tag."""
    match = re.search(r"enum Failure \{(.*?)\n\}", source, re.DOTALL)
    if match is None:
        raise AssertionError("enum Failure is not declared")
    return re.findall(r"^\s+([A-Z]\w*)\b", match.group(1), re.MULTILINE)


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

    def test_wire_error_codes_match_the_declarations_and_core(self) -> None:
        wire = wire_codes(WIRE.read_text(encoding="utf-8"))
        declared = declared_labels(
            DECLARATIONS.read_text(encoding="utf-8"), "ErrorCode"
        )
        core = {serde_label(code) for code in label_manifest()["error_code"]}
        self.assertCountEqual(wire, declared)
        self.assertEqual(set(wire) - core, set(WASM_ONLY_CODES))


if __name__ == "__main__":
    unittest.main()
