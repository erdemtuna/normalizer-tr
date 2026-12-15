import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.wasm.check import keep_bundle, main


class KeepBundleTests(unittest.TestCase):
    def test_copies_generated_declarations_only_into_an_empty_directory(self) -> None:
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

    @patch("scripts.wasm.check.build_bundle")
    def test_unusable_bundle_output_fails_before_building(
        self, build_bundle: MagicMock
    ) -> None:
        with tempfile.TemporaryDirectory() as work:
            stale = Path(work) / "stale"
            stale.mkdir()
            (stale / "index.mjs").write_text("export {};\n", encoding="utf-8")
            file = Path(work) / "file"
            file.write_text("", encoding="utf-8")
            for output in (stale, file):
                with (
                    self.subTest(output=output.name),
                    patch(
                        "sys.argv",
                        ["scripts.wasm.check", "--bundle-output", str(output)],
                    ),
                    self.assertRaisesRegex(RuntimeError, "empty bundle output"),
                ):
                    main()
        build_bundle.assert_not_called()


if __name__ == "__main__":
    unittest.main()
