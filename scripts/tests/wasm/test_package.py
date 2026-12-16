import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from scripts.common import write
from scripts.wasm.packaging import inspect
from scripts.wasm.registry import (
    MANIFEST,
    REPOSITORY,
    check_dispatch,
    release_record,
    require_newer_than_latest,
    verify_artifact,
    verify_registry,
)


class WasmPackageTests(unittest.TestCase):
    def test_tarball_rejects_unreviewed_members_invalid_wasm_and_version_drift(
        self,
    ) -> None:
        manifest: dict[str, Any] = {
            "name": "normalizer-tr",
            "version": "0.9.0",
            "files": ["engine_bg.wasm"],
        }
        valid = b"\x00asm\x01\x00\x00\x00"
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "test.tgz"

            def pack(
                meta: dict[str, Any],
                wasm: bytes = valid,
                extras: Iterable[tuple[str, bytes]] = (),
            ) -> None:
                entries = [
                    ("package/package.json", json.dumps(meta).encode()),
                    ("package/engine_bg.wasm", wasm),
                    *extras,
                ]
                with tarfile.open(path, "w:gz") as archive:
                    for name, contents in entries:
                        member = tarfile.TarInfo(name)
                        member.size = len(contents)
                        archive.addfile(member, io.BytesIO(contents))

            pack(manifest)
            inspect(path, manifest)
            for meta, wasm, extras, error in (
                (manifest, valid, [("package/engine_bg.wasm", valid)], "contents"),
                (manifest, valid, [("package/test.mjs", b"secret")], "contents"),
                (manifest, b"wrong", [], "WebAssembly header"),
                ({**manifest, "version": "0.0.0"}, valid, [], "manifest"),
            ):
                with self.subTest(error=error):
                    pack(meta, wasm, extras)
                    with self.assertRaisesRegex(RuntimeError, error):
                        inspect(path, manifest)

    @patch("scripts.wasm.registry.preflight")
    def test_gate_requires_a_canonical_stable_tag_for_privileged_modes(
        self, preflight: MagicMock
    ) -> None:
        for repository, ref, publish, bootstrap, message in (
            (REPOSITORY, "refs/heads/main", True, False, "matching release tag"),
            (REPOSITORY, "refs/heads/main", False, True, "matching release tag"),
            (REPOSITORY, "refs/tags/v0.9.0", True, True, "not both"),
            (REPOSITORY, "refs/tags/v0.9.0-rc.1", False, True, "stable"),
            ("fork/normalizer-tr", "refs/tags/v0.9.0", True, False, "upstream"),
        ):
            with (
                self.subTest(ref=ref, publish=publish, bootstrap=bootstrap),
                self.assertRaisesRegex(RuntimeError, message),
            ):
                check_dispatch(repository, ref, publish=publish, bootstrap=bootstrap)
        preflight.assert_not_called()
        check_dispatch(REPOSITORY, "refs/tags/v0.9.0", publish=False, bootstrap=True)
        preflight.assert_called_once_with("v0.9.0", REPOSITORY)

    @patch("scripts.wasm.registry.command", return_value="a" * 40)
    @patch("scripts.wasm.registry.version", new=MagicMock(return_value="0.9.0"))
    def test_artifact_binds_tarball_source_and_tag(self, command: MagicMock) -> None:
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            path = directory / "normalizer-tr-0.9.0.tgz"
            path.write_bytes(b"first")
            tag = "v0.9.0"
            record = release_record(directory, tag)
            write(directory / MANIFEST, record)
            self.assertEqual(verify_artifact(directory, tag), record)
            with self.assertRaisesRegex(RuntimeError, "do not match"):
                verify_artifact(directory, "v0.9.1")
            command.return_value = "b" * 40
            with self.assertRaisesRegex(RuntimeError, "do not match"):
                verify_artifact(directory, tag)
            command.return_value = record["source_sha"]
            path.write_bytes(b"different")
            with self.assertRaisesRegex(RuntimeError, "do not match"):
                verify_artifact(directory, tag)

    @patch("scripts.wasm.registry.npm")
    @patch("scripts.wasm.registry.verify_artifact")
    def test_registry_rejects_mismatched_metadata_before_downloading(
        self, verify: MagicMock, npm: MagicMock
    ) -> None:
        verify.return_value = {"version": "0.9.0", "integrity": "sha512-reviewed"}
        npm.return_value = subprocess.CompletedProcess(
            [], 0, stdout='"sha512-different"', stderr=""
        )
        with self.assertRaisesRegex(RuntimeError, "Registry integrity differs"):
            verify_registry(Path("verified"))
        npm.assert_called_once()

    @patch("scripts.wasm.registry.npm_metadata")
    def test_publication_requires_a_strictly_newer_stable_registry_version(
        self, metadata: MagicMock
    ) -> None:
        metadata.return_value = "0.9.9"
        require_newer_than_latest("0.10.0")
        metadata.assert_called_once_with("normalizer-tr", "dist-tags.latest")
        for latest in ("0.10.0", "0.11.0", "1.0.0"):
            metadata.return_value = latest
            with (
                self.subTest(latest=latest),
                self.assertRaisesRegex(RuntimeError, "newer"),
            ):
                require_newer_than_latest("0.10.0")
        for invalid in (None, "0.9.9-beta.1", {"version": "0.9.9"}):
            metadata.return_value = invalid
            with (
                self.subTest(latest=invalid),
                self.assertRaisesRegex(RuntimeError, "stable"),
            ):
                require_newer_than_latest("0.10.0")
        metadata.return_value = "0.9.9"
        with self.assertRaisesRegex(RuntimeError, "0.10.0-rc.1 must be a stable"):
            require_newer_than_latest("0.10.0-rc.1")
