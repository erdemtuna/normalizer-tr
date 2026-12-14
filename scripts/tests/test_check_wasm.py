import tempfile
import unittest
from pathlib import Path

from scripts.check_wasm import keep_bundle


class KeepBundleTests(unittest.TestCase):
    def test_copies_generated_declarations_only_into_an_empty_directory(self):
        with tempfile.TemporaryDirectory() as work:
            bundle = Path(work) / "bundle"
            (bundle / "generated").mkdir(parents=True)
            (bundle / "index.mjs").write_text("export {};\n", encoding="utf-8")
            (bundle / "generated" / "normalizer_tr.d.ts").write_text(
                "export {};\n", encoding="utf-8"
            )
            output = Path(work) / "kept"
            output.mkdir()
            keep_bundle(bundle, output)
            self.assertTrue((output / "generated" / "normalizer_tr.d.ts").is_file())
            with self.assertRaisesRegex(RuntimeError, "empty bundle output"):
                keep_bundle(bundle, output)


if __name__ == "__main__":
    unittest.main()
