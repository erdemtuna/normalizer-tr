import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.common import PYTHON_CONSUMER, RUST_CONSUMER
from scripts.release.consumers import (
    PYTHON_LEGACY_CONSUMER,
    ConsumerSources,
    PythonConsumer,
    check_root_version,
    detect,
    tag_tree,
)
from scripts.release.source import SourceProvenance

RELEASE = "1.2.3"
TAG = "v" + RELEASE
RUN_ID = "40506752379"
# Deterministic, isolated commits: no user, system or signing configuration.
GIT_ENVIRONMENT = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "Release",
    "GIT_AUTHOR_EMAIL": "release@example.invalid",
    "GIT_COMMITTER_NAME": "Release",
    "GIT_COMMITTER_EMAIL": "release@example.invalid",
}


def write(root: Path, path: Path | str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))


class TagTreeTests(unittest.TestCase):
    """Consumers come from the validated tag commit, not the working tree."""

    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repository = self.directory / "repository"
        self.repository.mkdir()
        self.git("init", "-q")
        write(self.repository, "Cargo.toml", f'[package]\nversion = "{RELEASE}"\n')
        write(self.repository, RUST_CONSUMER, "// tagged consumer\n")
        write(self.repository, PYTHON_CONSUMER, "# tagged consumer\n")
        write(self.repository, "README.md", "not consumer tooling\n")
        self.head = self.commit("release")
        self.git("tag", "-a", "-m", TAG, TAG)
        write(self.repository, RUST_CONSUMER, "// unreleased API\n")
        self.later = self.commit("later")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.repository), *args],
            env={**os.environ, **GIT_ENVIRONMENT},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def commit(self, message: str) -> str:
        self.git("add", "--all")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def extract(self, tag: str = TAG, head: str | None = None) -> Path:
        destination = self.directory / "tree"
        destination.mkdir(exist_ok=True)
        source = SourceProvenance(RUN_ID, head or self.head, tag)
        return tag_tree(source, destination, self.repository)

    def test_extracts_only_the_tagged_consumer_tooling(self) -> None:
        tree = self.extract()
        self.assertEqual(
            (tree / RUST_CONSUMER).read_text(encoding="utf-8"), "// tagged consumer\n"
        )
        self.assertTrue((tree / PYTHON_CONSUMER).is_file())
        self.assertFalse((tree / "README.md").exists())
        check_root_version(tree, RELEASE, TAG)

    def test_local_tag_must_name_the_validated_commit(self) -> None:
        self.extract()
        for tag, head, message in (
            ("v9.9.9", self.head, "local v9.9.9 tag"),
            (TAG, self.later, "does not identify"),
        ):
            with (
                self.subTest(tag=tag, head=head),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                self.extract(tag, head)

    def test_tag_cargo_version_must_be_the_manifest_version(self) -> None:
        with self.assertRaisesRegex(
            RuntimeError, f"{TAG} is at version {RELEASE}"
        ) as raised:
            check_root_version(self.extract(), "1.2.4", TAG)
        # A tag that disagrees with itself is not fixed by another checkout.
        self.assertNotIn("check out", str(raised.exception))


class DetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write(self.root, RUST_CONSUMER, "")

    def test_python_entry_follows_the_tag_layout(self) -> None:
        expected = (
            (PYTHON_LEGACY_CONSUMER, "legacy", ("-m", "scripts.verification")),
            (PYTHON_CONSUMER, "standalone", ("-I", str(self.root / PYTHON_CONSUMER))),
        )
        # Each newer layout takes precedence over the files that remain beside it.
        for path, entry, arguments in expected:
            write(self.root, path, "")
            with self.subTest(entry=entry):
                consumer = detect(self.root, ["pypi"], "tag").python
                assert consumer is not None
                self.assertEqual(consumer.entry, entry)
                self.assertEqual(consumer.arguments[: len(arguments)], arguments)
                self.assertEqual(consumer.cwd, self.root)
        self.assertEqual(
            PythonConsumer(
                "legacy", ("-m", "scripts.verification", "consume"), self.root
            ).command(Path("python"), Path("out")),
            ["python", "-m", "scripts.verification", "consume", "out"],
        )

    def test_verification_runner_is_not_a_wheel_consumer(self) -> None:
        # Trees after v0.10.0 keep this runner, which has no `consume` action.
        write(self.root, "scripts/verification/run.py", "")
        with self.assertRaisesRegex(RuntimeError, "no installed-wheel"):
            detect(self.root, ["pypi"], "tag")

    def test_only_requested_registries_need_a_consumer(self) -> None:
        self.assertEqual(
            detect(self.root, ["crates"], "tag"),
            ConsumerSources("tag", self.root / RUST_CONSUMER, None),
        )
        with self.assertRaisesRegex(RuntimeError, "tag has no installed-wheel"):
            detect(self.root, ["crates", "pypi"], "tag")
        (self.root / RUST_CONSUMER).unlink()
        write(self.root, PYTHON_CONSUMER, "")
        self.assertIsNone(detect(self.root, ["pypi"], "tag").rust)
        with self.assertRaisesRegex(RuntimeError, "tag has no Rust registry consumer"):
            detect(self.root, ["pypi", "crates"], "tag")
