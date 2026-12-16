"""Select the cargo-semver-checks release type from the base and head versions."""

import re
from pathlib import Path

from scripts.common import version

PATCH = "patch"
MAJOR = "major"
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _version(text: str) -> tuple[int, int, int]:
    match = _VERSION.fullmatch(text)
    if match is None:
        raise RuntimeError(f"unsupported core version {text!r}; expected X.Y.Z")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def release_type(base: str, head: str) -> str:
    """Relax API checks only for a 0.x minor bump; otherwise keep patch strictness.

    Before 1.0 a minor bump is the documented breaking release. Any other version
    pair, including equal versions and post-1.0 versions, keeps patch strictness.
    """
    base_version, head_version = _version(base), _version(head)
    if head_version < base_version:
        raise RuntimeError(f"core version decreased from {base} to {head}")
    base_major, base_minor, _ = base_version
    head_major, head_minor, _ = head_version
    if base_major == head_major == 0 and head_minor > base_minor:
        return MAJOR
    return PATCH


def checkout_release_type(base: Path, head: Path) -> str:
    return release_type(version(base), version(head))
