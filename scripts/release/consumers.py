"""Locate the consumer sources that registry verification runs.

Verifying an existing release must exercise the consumers that shipped with it,
not the dispatch checkout's newer ones, which may use unreleased APIs. The
newest verifier therefore drives archived consumers: their paths and the Python
consumer's interface (`<output>` argument, an existing `<output>/reports`
directory, the report path and its `normalizer_id`) stay compatible unless
detection keeps the older layout.
"""

import subprocess
import tarfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.common import (
    PYTHON_CONSUMER,
    ROOT,
    RUST_CONSUMER,
    version,
)

from .source import SourceProvenance

# Release tags up to v0.10.0 ran the checks inside this verification module.
PYTHON_LEGACY_CONSUMER = Path("scripts/verification.py")
# Only the version source and the consumer tooling are extracted from a tag.
TAG_TREE_PATHS = ("Cargo.toml", "scripts")
CHECKOUT = "checkout"
# Only a checkout can be fixed by checking out another revision.
CHECKOUT_VERSION_HINT = (
    "; check out the release version or pass the validated source run"
)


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


def tag_tree(
    source: SourceProvenance, destination: Path, repository: Path = ROOT
) -> Path:
    """Extract the consumer tooling of the validated tag commit into `destination`.

    The local tag must name the same commit the source run was validated against.
    """
    tag, head = source.tag, source.head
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


def check_root_version(root: Path, release: str, origin: str) -> None:
    """Require the consumers' source tree to be at the release under verification."""
    found = version(root)
    if found != release:
        hint = CHECKOUT_VERSION_HINT if origin == CHECKOUT else ""
        raise RuntimeError(
            f"{origin} is at version {found}, not the manifest's {release}{hint}"
        )
