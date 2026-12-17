import re
import tempfile
import unittest
from pathlib import Path

from scripts.common import ROOT
from scripts.wasm.llms import (
    BLOB_BASE,
    CORPUS,
    DOCUMENTS,
    INDEX,
    RAW_BASE,
    absolute_links,
    render_corpus,
    render_index,
    write_agent_files,
)

RELATIVE_LINK = re.compile(r"\]\((?![A-Za-z][A-Za-z0-9+.-]*:)")


class AbsoluteLinkTests(unittest.TestCase):
    def test_relative_links_resolve_against_the_source_file_on_main(self) -> None:
        for target, expected in (
            ("fallback.md#ranges", f"{BLOB_BASE}docs/fallback.md#ranges"),
            ("../CHANGELOG.md", f"{BLOB_BASE}CHANGELOG.md"),
            ("#history", f"{BLOB_BASE}docs/normalization.md#history"),
            ("/src/lib.rs", f"{BLOB_BASE}src/lib.rs"),
        ):
            with self.subTest(target=target):
                self.assertEqual(
                    absolute_links(f"See [x]({target}).\n", "docs/normalization.md"),
                    f"See [x]({expected}).\n",
                )

    def test_absolute_links_titles_and_code_fences_are_preserved(self) -> None:
        text = (
            '[a](https://example.com/a) [m](mailto:x@example.com) [t](b.md "Title")\n'
            "```markdown\n[kept](b.md)\n```\n"
        )
        self.assertEqual(
            absolute_links(text, "README.md"),
            text.replace('(b.md "Title")', f'({BLOB_BASE}b.md "Title")', 1),
        )

    def test_links_outside_the_repository_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            absolute_links("[x](../../secret.md)", "docs/a.md")


class AgentFileTests(unittest.TestCase):
    def test_index_follows_the_llms_txt_layout_and_links_every_document(
        self,
    ) -> None:
        index = render_index()
        self.assertRegex(index, r"\A# normalizer-tr\n\n> \S[^\n]*\n\n\S")
        self.assertIn(f"[{CORPUS}]({CORPUS})", index)
        for document in DOCUMENTS:
            with self.subTest(document=document.path):
                self.assertTrue((ROOT / document.path).is_file())
                self.assertRegex(
                    index,
                    rf"\n- \[[^\]\n]+\]\({re.escape(RAW_BASE + document.path)}\): \S",
                )
        sections = re.findall(r"^## (.+)$", index, re.MULTILINE)
        self.assertEqual(
            sections, list(dict.fromkeys(document.section for document in DOCUMENTS))
        )

    def test_corpus_contains_every_document_with_absolute_links(self) -> None:
        corpus = render_corpus()
        self.assertTrue(corpus.startswith("# normalizer-tr documentation\n\n> "))
        for document in DOCUMENTS:
            with self.subTest(document=document.path):
                self.assertIn(f"\nSource: {BLOB_BASE}{document.path}\n", corpus)
        self.assertIsNone(RELATIVE_LINK.search(corpus))

    def test_written_files_use_lf_line_endings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            write_agent_files(output)
            for name in (INDEX, CORPUS):
                with self.subTest(name=name):
                    self.assertNotIn(b"\r", (output / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
