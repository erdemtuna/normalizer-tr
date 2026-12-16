"""Select the cargo-semver-checks release type from the base and head versions."""

from pathlib import Path

from scripts.common import (
    FIRST_STABLE_MAJOR,
    StableVersion,
    parse_stable_version,
    release_level,
    version,
)

PATCH = "patch"
MAJOR = "major"


def _stable(text: str) -> StableVersion:
    parsed = parse_stable_version(text)
    if parsed is None:
        raise RuntimeError(f"unsupported core version {text!r}; expected X.Y.Z")
    return parsed


def release_type(base: str, head: str) -> str:
    """Relax API checks only for a 0.x minor bump; otherwise keep patch strictness.

    Before 1.0 a minor bump is the documented breaking release. Any other version
    pair keeps patch strictness: equal versions, patch bumps, the `0.x -> 1.0.0`
    bump and every post-1.0 change, until a post-1.0 policy is decided. Release
    preflight (`scripts/release/preflight.py`) applies the broader changelog rule
    that also covers non-Rust breaks, so it may accept notes this gate would not.
    """
    base_version, head_version = _stable(base), _stable(head)
    if head_version == base_version:
        return PATCH
    level = release_level(base_version, head_version)
    if head_version[0] < FIRST_STABLE_MAJOR and level == "minor":
        return MAJOR
    return PATCH


def checkout_release_type(base: Path, head: Path) -> str:
    return release_type(version(base), version(head))
