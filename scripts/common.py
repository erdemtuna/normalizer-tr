"""Shared repository paths, report IO, and ordered policy-fixture loading."""

import hashlib
import json
import os
import re
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeAlias, TypedDict

ROOT = Path(__file__).resolve().parents[1]
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
"""A full lowercase hexadecimal Git commit ID, as GitHub event payloads carry."""

JsonObject: TypeAlias = dict[str, Any]
"""A decoded JSON object whose schema the caller validates before trusting it."""
JsonMapping: TypeAlias = Mapping[str, Any]
"""A read-only view of a decoded JSON object, such as release or registry metadata."""
StableVersion: TypeAlias = tuple[int, int, int]
"""A published MAJOR.MINOR.PATCH release, ordered numerically."""

STABLE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
RELEASE_TAG_PREFIX = "v"

# Registry verification reads these consumer contracts from archived release
# tags: moving a file or changing the report path breaks verification of the
# releases that shipped it.
RUST_CONSUMER = Path("scripts/rust/core_consumer.rs")
PYTHON_CONSUMER = Path("scripts/python/wheel_consumer.py")
PYTHON_CONSUMER_REPORT = Path("reports/python-consumer.json")


class FileRecord(TypedDict):
    path: str
    sha256: str
    bytes: int


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(path: Path) -> FileRecord:
    return {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size}


def write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def append_to_file_from_env(variable: str, text: str) -> None:
    """Append to a GitHub Actions file command such as `GITHUB_OUTPUT`."""
    with Path(os.environ[variable]).open("a", encoding="utf-8") as stream:
        stream.write(text)


def append_step_summary(summary: str) -> None:
    """Append Markdown to the GitHub Actions job summary when one is configured."""
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open(
            "a", encoding="utf-8"
        ) as stream:
            stream.write(summary)


def version(root: Path | None = None) -> str:
    manifest = tomllib.loads(
        ((ROOT if root is None else root) / "Cargo.toml").read_text(encoding="utf-8")
    )
    release = manifest["package"]["version"]
    if not isinstance(release, str):
        raise TypeError("Cargo.toml package.version must be a string")
    return release


def parse_stable_version(value: str) -> StableVersion | None:
    """Parse a release version without pre-release, build or leading-zero parts."""
    match = STABLE_VERSION.fullmatch(value)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def release_tag_name(release: str) -> str:
    return RELEASE_TAG_PREFIX + release


FIRST_STABLE_MAJOR = 1


def release_level(previous: StableVersion, current: StableVersion) -> str:
    """Classify an increasing version change as major, minor or patch."""
    if current <= previous:
        raise RuntimeError(f"release version must increase from {previous}")
    if current[0] != previous[0]:
        return "major"
    return "minor" if current[1] != previous[1] else "patch"


def parse_release_tag(tag: str) -> StableVersion | None:
    """Parse a `vMAJOR.MINOR.PATCH` release tag name, or return None."""
    if not tag.startswith(RELEASE_TAG_PREFIX):
        return None
    return parse_stable_version(tag.removeprefix(RELEASE_TAG_PREFIX))


def command(*args: str) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def source_revisions(*roots: Path) -> dict[Path, str]:
    revisions = {}
    for root in dict.fromkeys(roots):
        args = ["git", "-C", str(root)]
        revision = subprocess.check_output(
            [*args, "rev-parse", "HEAD"], text=True
        ).strip()
        changes = subprocess.check_output(
            [*args, "status", "--porcelain=v1", "--untracked-files=no"], text=True
        ).strip()
        if changes:
            raise RuntimeError(
                f"comparison requires clean tracked sources: {root}\n{changes}"
            )
        if (
            subprocess.check_output([*args, "rev-parse", "HEAD"], text=True).strip()
            != revision
        ):
            raise RuntimeError(
                f"source revision changed while capturing provenance: {root}"
            )
        revisions[root] = revision
    return revisions


def check_source_revisions(expected: Mapping[Path, str]) -> None:
    actual = source_revisions(*expected)
    for root, revision in expected.items():
        if actual[root] != revision:
            raise RuntimeError(f"source revision changed during comparison: {root}")


def policy_contract_fixture(
    root: Path | None = None,
) -> tuple[list[JsonObject], list[Path]]:
    catalog = (
        (ROOT if root is None else root) / "tests" / "fixtures" / "policy-contract.json"
    )
    files = [catalog] + [
        catalog.parent / name
        for name in json.loads(catalog.read_text(encoding="utf-8"))
    ]
    cases: list[JsonObject] = [
        case
        for file in files[1:]
        for case in json.loads(file.read_text(encoding="utf-8"))
    ]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise RuntimeError("policy-contract fixture must have unique nonempty cases")
    return cases, files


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
