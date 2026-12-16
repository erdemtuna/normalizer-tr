"""Read the reserved release-classification sections of CHANGELOG.md."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

UNRELEASED = "Unreleased"
BREAKING_CHANGES = "Breaking changes"
BEHAVIOR_CHANGES = "Behavior changes"
RESERVED_HEADINGS = (BREAKING_CHANGES, BEHAVIOR_CHANGES)

ENTRY_PREFIX = "## "
SECTION_PREFIX = "### "
FENCE = "```"
ENTRY_TITLE = re.compile(r"(?P<title>[^\s]+)(?: - \d{4}-\d{2}-\d{2})?")


def _spelling_key(heading: str) -> str:
    """Fold case, British spelling and plurality so near-misses compare equal."""
    words = heading.casefold().replace("behaviour", "behavior").rstrip(" :").split()
    return " ".join(word.removesuffix("s") for word in words)


_RESERVED_KEYS = {_spelling_key(heading): heading for heading in RESERVED_HEADINGS}


@dataclass(frozen=True)
class Entry:
    """One `## <version or Unreleased>` entry and its body lines."""

    title: str
    lines: tuple[str, ...]

    def headings(self) -> Iterator[str]:
        """Yield `###` section headings outside fenced blocks, in order."""
        for line, fenced in _structural_lines(self.lines):
            if not fenced and line.startswith(SECTION_PREFIX):
                yield line[len(SECTION_PREFIX) :].strip()

    def section(self, heading: str) -> str | None:
        """Return the stripped text under `### heading`, or None when absent."""
        body: list[str] | None = None
        for line, fenced in _structural_lines(self.lines):
            if not fenced and line.startswith(SECTION_PREFIX):
                if body is not None:
                    break
                if line[len(SECTION_PREFIX) :].strip() == heading:
                    body = []
                continue
            if body is not None:
                body.append(line)
        return None if body is None else "\n".join(body).strip()

    def has_content(self, heading: str) -> bool:
        return bool(self.section(heading))

    def misspelled_reserved_headings(self) -> list[tuple[str, str]]:
        """Return `(written, reserved)` pairs for headings a check would miss."""
        return [
            (heading, reserved)
            for heading in self.headings()
            if (reserved := _RESERVED_KEYS.get(_spelling_key(heading))) is not None
            and heading != reserved
        ]


def _structural_lines(lines: tuple[str, ...]) -> Iterator[tuple[str, bool]]:
    """Yield lines with whether they sit inside a fenced block."""
    fenced = False
    for line in lines:
        if line.startswith(FENCE):
            fenced = not fenced
            yield line, True
            continue
        yield line, fenced


def entries(text: str) -> list[Entry]:
    """Split changelog text into its second-level entries, in file order."""
    found: list[Entry] = []
    title: str | None = None
    lines: list[str] = []
    for line, fenced in _structural_lines(tuple(text.splitlines())):
        if not fenced and line.startswith(ENTRY_PREFIX):
            if title is not None:
                found.append(Entry(title, tuple(lines)))
            match = ENTRY_TITLE.fullmatch(line[len(ENTRY_PREFIX) :].strip())
            if match is None:
                raise RuntimeError(f"unrecognized changelog entry heading: {line!r}")
            title, lines = match["title"], []
        elif title is not None:
            lines.append(line)
    if title is not None:
        found.append(Entry(title, tuple(lines)))
    return found


def entry(text: str, title: str) -> Entry | None:
    return next((item for item in entries(text) if item.title == title), None)


def read(root: Path) -> str:
    return (root / "CHANGELOG.md").read_text(encoding="utf-8")
