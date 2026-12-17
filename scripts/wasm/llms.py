"""Render the llms.txt agent index and the llms-full.txt corpus for the Pages site.

Both files derive from the repository's Markdown sources on `main`, so the
published playground never carries a hand-maintained copy of the documentation.
"""

import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from scripts.common import ROOT, manifest_description

INDEX = "llms.txt"
CORPUS = "llms-full.txt"
PROJECT = "normalizer-tr"
REPOSITORY = "erdemtuna/normalizer-tr"
BRANCH = "main"
SITE = "https://erdemtuna.dev/normalizer-tr/"
RAW_BASE = f"https://raw.githubusercontent.com/{REPOSITORY}/{BRANCH}/"
BLOB_BASE = f"https://github.com/{REPOSITORY}/blob/{BRANCH}/"
PACKAGES = (
    ("crates.io", "https://crates.io/crates/normalizer-tr"),
    ("PyPI", "https://pypi.org/project/normalizer-tr/"),
    ("npm", "https://www.npmjs.com/package/normalizer-tr"),
)

INLINE_LINK = re.compile(r"(\]\()(?P<target>[^)\s]+)(?P<rest>[^)]*\))")
URI_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
FENCE = re.compile(r"\s*(```|~~~)")
INTRO_SKIP = ("#", "[![", "<!--")


@dataclass(frozen=True)
class Document:
    path: str
    section: str
    note: str
    title: str | None = None


DOCUMENTS = (
    Document(
        "README.md",
        "Guides",
        "Overview, examples and quickstarts for Rust, Python and JavaScript",
        title="README",
    ),
    Document(
        "bindings/python/README.md",
        "Guides",
        "Python installation, API, results, errors and typing",
    ),
    Document(
        "bindings/wasm/README.md",
        "Guides",
        "Node.js and browser package, API and the playground",
    ),
    Document(
        "docs/normalization.md",
        "Reference",
        "Supported notation, readings, policies, hints and errors",
    ),
    Document(
        "docs/fallback.md",
        "Reference",
        "Source-faithful rendering of ambiguous or unsupported input",
    ),
    Document(
        "docs/compatibility.md",
        "Reference",
        "Release levels, upgrades and cache keys",
    ),
    Document(
        "CHANGELOG.md",
        "Changes",
        "Versioned changes and migration requirements",
    ),
)


def _source(document: Document, root: Path) -> str:
    return (root / document.path).read_text(encoding="utf-8")


def _title(document: Document, text: str) -> str:
    if document.title is not None:
        return document.title
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    raise ValueError(f"{document.path} has no level-one heading")


def _intro(readme: str) -> str:
    """Return the README's first prose paragraph, joined onto one line."""
    for block in readme.split("\n\n"):
        stripped = block.strip()
        if stripped and not stripped.startswith(INTRO_SKIP):
            return " ".join(line.strip() for line in stripped.splitlines())
    raise ValueError("README.md has no introductory paragraph")


def _absolute(target: str, source: str) -> str:
    if URI_SCHEME.match(target):
        return target
    path, separator, fragment = target.partition("#")
    if path:
        resolved = posixpath.normpath(
            path.lstrip("/")
            if path.startswith("/")
            else posixpath.join(posixpath.dirname(source), path)
        )
        if resolved == ".." or resolved.startswith("../"):
            raise ValueError(f"{source} links outside the repository: {target}")
    else:
        resolved = source
    return f"{BLOB_BASE}{resolved}{separator}{fragment}"


def absolute_links(text: str, source: str) -> str:
    """Point relative Markdown links at `main` on GitHub, outside code fences."""
    lines = []
    fenced = False
    for line in text.splitlines(keepends=True):
        fence = FENCE.match(line) is not None
        fenced ^= fence
        lines.append(
            line
            if fenced or fence
            else INLINE_LINK.sub(
                lambda match: (
                    match[1] + _absolute(match["target"], source) + match["rest"]
                ),
                line,
            )
        )
    return "".join(lines)


def _header(root: Path, title: str = PROJECT) -> list[str]:
    return [f"# {title}", "", f"> {manifest_description(root)}", ""]


def render_index(root: Path = ROOT, documents: Iterable[Document] = DOCUMENTS) -> str:
    documents = tuple(documents)
    packages = ", ".join(f"[{name}]({url})" for name, url in PACKAGES)
    lines = [
        *_header(root),
        _intro((root / "README.md").read_text(encoding="utf-8")),
        "",
        f"- Playground: [{SITE}]({SITE})",
        f"- Packages: {packages}",
        f"- Every document below in one file: [{CORPUS}]({CORPUS})",
    ]
    sections: dict[str, list[Document]] = {}
    for document in documents:
        sections.setdefault(document.section, []).append(document)
    for section, members in sections.items():
        lines += ["", f"## {section}", ""]
        lines += [
            f"- [{_title(document, _source(document, root))}]"
            f"({RAW_BASE}{document.path}): {document.note}"
            for document in members
        ]
    return "\n".join(lines) + "\n"


def render_corpus(root: Path = ROOT, documents: Iterable[Document] = DOCUMENTS) -> str:
    parts = ["\n".join(_header(root, f"{PROJECT} documentation"))]
    for document in documents:
        text = absolute_links(_source(document, root), document.path).strip()
        parts.append(f"---\n\nSource: {BLOB_BASE}{document.path}\n\n{text}\n")
    return "\n".join(parts)


def write_agent_files(output: Path, root: Path = ROOT) -> None:
    for name, text in ((INDEX, render_index(root)), (CORPUS, render_corpus(root))):
        (output / name).write_text(text, encoding="utf-8", newline="\n")
