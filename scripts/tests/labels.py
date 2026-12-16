"""The core label manifest, shared by the binding and tooling parity tests."""

import json
from pathlib import Path

from scripts.common import ROOT


def label_manifest(root: Path | None = None) -> dict[str, list[str]]:
    """Core result and error labels, in declaration order, as lowercase labels."""
    path = (ROOT if root is None else root) / "tests" / "fixtures" / "labels.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not all(
        isinstance(labels, list) and all(isinstance(label, str) for label in labels)
        for labels in manifest.values()
    ):
        raise RuntimeError(f"{path}: expected lists of labels")
    return manifest


def serde_label(label: str) -> str:
    """Convert a lowercase label such as ``unicode_code_point`` to its Serde name."""
    return "".join(part.capitalize() for part in label.split("_"))
