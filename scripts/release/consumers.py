"""Locate the consumer sources that registry verification runs.

Verifying an existing release must exercise the consumers that shipped with it,
not the dispatch checkout's newer ones, which may use unreleased APIs. Their
paths are therefore read from archived release tags: moving or renaming them
breaks verification of earlier releases unless detection keeps the old layout.
"""

import subprocess
import tarfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.common import COMMIT_SHA, ROOT, version

RUST_CONSUMER = Path("scripts/rust/core_consumer.rs")
PYTHON_CONSUMER = Path("scripts/python/wheel_consumer.py")
# Before the standalone file, the checks ran in the verification package: as the
# `scripts/verification.py` module in tags up to v0.10.0, then as
# `scripts/verification/run.py` on main until the standalone consumer replaced it.
PYTHON_PACKAGE_CONSUMER = Path("scripts/verification/run.py")
PYTHON_LEGACY_CONSUMER = Path("scripts/verification.py")
# Only the version source and the consumer tooling are extracted from a tag.
TAG_TREE_PATHS = ("Cargo.toml", "scripts")
CHECKOUT = "checkout"


@dataclass(frozen=True)
class PythonConsumer:
    """An installed-wheel consumer: interpreter arguments before the output path."""

    entry: str
    arguments: tuple[str, ...]
    cwd: Path

    def command(self, python: Path, output: Path) -> list[str]:
        return [str(python), *self.arguments, str(output)]


@dataclass(frozen=True)
class ConsumerSources:
    """Consumers for the requested registries and the revision they came from."""

    origin: str
    rust: Path | None
    python: PythonConsumer | None


def python_consumer(root: Path) -> PythonConsumer | None:
    if (root / PYTHON_CONSUMER).is_file():
        return PythonConsumer("standalone", ("-I", str(root / PYTHON_CONSUMER)), root)
    if (root / PYTHON_PACKAGE_CONSUMER).is_file():
        return PythonConsumer(
            "package", ("-m", "scripts.verification.run", "consume"), root
        )
    if (root / PYTHON_LEGACY_CONSUMER).is_file():
        return PythonConsumer("legacy", ("-m", "scripts.verification", "consume"), root)
    return None


def detect(root: Path, registries: Sequence[str], origin: str) -> ConsumerSources:
    """Require a consumer for every requested registry under `root`."""
    rust = root / RUST_CONSUMER if "crates" in registries else None
    if rust is not None and not rust.is_file():
        raise RuntimeError(f"{origin} has no Rust registry consumer: {RUST_CONSUMER}")
    python = python_consumer(root) if "pypi" in registries else None
    if "pypi" in registries and python is None:
        raise RuntimeError(f"{origin} has no installed-wheel registry consumer")
    return ConsumerSources(origin, rust, python)


def tag_tree(tag: str, head: str, destination: Path, repository: Path = ROOT) -> Path:
    """Extract the consumer tooling of the validated tag commit into `destination`.

    The caller validates `tag` as a stable release tag; the local tag must name
    the same commit the source run was validated against.
    """
    if not COMMIT_SHA.fullmatch(head):
        raise RuntimeError("source revision must be a full commit ID")
    git = ["git", "-C", str(repository)]
    local = subprocess.run(
        [*git, "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if local != head:
        raise RuntimeError(
            f"local {tag} tag does not identify the validated source revision {head};"
            " fetch the release tags"
        )
    with subprocess.Popen(
        [*git, "archive", "--format=tar", head, "--", *TAG_TREE_PATHS],
        stdout=subprocess.PIPE,
    ) as archive:
        if archive.stdout is None:
            raise RuntimeError("git archive produced no output stream")
        try:
            with tarfile.open(fileobj=archive.stdout, mode="r|") as tar:
                tar.extractall(destination, filter="data")
        except tarfile.TarError as error:
            raise RuntimeError(
                f"cannot extract {tag} consumer sources: {error}"
            ) from error
    if archive.returncode:
        raise RuntimeError(f"git archive of {tag} failed with {archive.returncode}")
    return destination


def check_tag_versions(tag: str, tree: Path, release: str) -> None:
    tagged = version(tree)
    if tag != f"v{release}" or tagged != release:
        raise RuntimeError(
            f"release tag {tag}, its Cargo.toml version {tagged} and manifest"
            f" version {release} differ"
        )


def tag_origin(tag: str, head: str) -> str:
    return f"{tag} at {head}"
