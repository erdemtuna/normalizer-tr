"""Changelog sections are read by heading structure, not substring search."""

import unittest

from scripts.common import ROOT
from scripts.verification.changelog import (
    BEHAVIOR_CHANGES,
    BREAKING_CHANGES,
    UNRELEASED,
    entries,
    entry,
    read,
)

TEXT = """# Changelog

Preamble mentions ### Behavior changes without starting a section.

## Unreleased

### Behavior changes

- First.

#### Detail

- Nested.

```text
### Behavior changes
## 9.9.9
```

### Rust API

- Unrelated.

## 0.10.0 - 2026-12-11

### Added

- Package.

## 0.3.0

First registry release.
"""


class ChangelogTests(unittest.TestCase):
    def test_entries_follow_second_level_headings_outside_fences(self) -> None:
        self.assertEqual(
            [item.title for item in entries(TEXT)], [UNRELEASED, "0.10.0", "0.3.0"]
        )

    def test_section_ends_at_the_next_section_or_entry(self) -> None:
        unreleased = entry(TEXT, UNRELEASED)
        assert unreleased is not None
        section = unreleased.section(BEHAVIOR_CHANGES)
        assert section is not None
        self.assertTrue(section.startswith("- First."))
        self.assertIn("#### Detail", section)
        self.assertIn("```text\n### Behavior changes\n## 9.9.9\n```", section)
        self.assertNotIn("Unrelated", section)
        self.assertEqual(unreleased.section("Rust API"), "- Unrelated.")

    def test_missing_entries_and_sections_are_distinguished_from_empty(self) -> None:
        released = entry(TEXT, "0.10.0")
        assert released is not None
        self.assertIsNone(released.section(BEHAVIOR_CHANGES))
        self.assertFalse(released.has_content(BEHAVIOR_CHANGES))
        self.assertIsNone(entry(TEXT, "1.0.0"))
        empty = entry(
            "## Unreleased\n\n### Behavior changes\n\n### Added\n", UNRELEASED
        )
        assert empty is not None
        self.assertEqual(empty.section(BEHAVIOR_CHANGES), "")

    def test_unrecognized_entry_headings_fail(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "unrecognized"):
            entries("## 1.0.0 released on Monday\n")

    def test_reserved_heading_variants_are_reported(self) -> None:
        notes = entry(
            "## 0.10.1\n\n### Behaviour Changes\n\n- A.\n\n### Breaking change:\n\n"
            "### Behavior changes\n\n### Behavior and migration\n",
            "0.10.1",
        )
        assert notes is not None
        self.assertEqual(
            notes.misspelled_reserved_headings(),
            [
                ("Behaviour Changes", BEHAVIOR_CHANGES),
                ("Breaking change:", BREAKING_CHANGES),
            ],
        )

    def test_repository_changelog_parses(self) -> None:
        titles = [item.title for item in entries(read(ROOT))]
        self.assertEqual(titles[0], UNRELEASED)
        self.assertIn("0.8.2", titles)


if __name__ == "__main__":
    unittest.main()
