import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from scripts.common import version
from scripts.release.manifest import core_archive_name
from scripts.release.registry import (
    NETWORK_TIMEOUT,
    check_registry_files,
    download,
    fetch_json,
    verify_registry,
)

from .fixtures import http_error

VERSION = version()


class TimedOutBody(io.BytesIO):
    def read(self, _size: int | None = -1, /) -> bytes:
        raise TimeoutError("response body timed out")


class TimedOutWriter(io.BytesIO):
    def write(self, _buffer: object, /) -> int:
        raise TimeoutError("disk write timed out")


class RegistryTests(unittest.TestCase):
    def test_registry_requires_exact_names_and_checksums(self) -> None:
        expected = [{"name": "wheel.whl", "sha256": "abc"}]
        check_registry_files(expected, expected)
        for actual in (
            [],
            expected * 2,
            [{"name": "wheel.whl", "sha256": "different"}],
        ):
            with self.subTest(actual=actual), self.assertRaises(RuntimeError):
                check_registry_files(expected, actual)

    def test_download_checks_actual_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            data = b"reviewed bytes"
            with patch(
                "scripts.release.registry.urllib.request.urlopen",
                return_value=io.BytesIO(data),
            ):
                download(
                    "https://registry/file",
                    Path(directory) / "good",
                    hashlib.sha256(data).hexdigest(),
                )
            with (
                patch(
                    "scripts.release.registry.urllib.request.urlopen",
                    return_value=io.BytesIO(data),
                ),
                self.assertRaisesRegex(RuntimeError, "bytes differ"),
            ):
                download("https://registry/file", Path(directory) / "bad", "wrong")

    def test_registry_status_is_not_a_success_shaped_missing_package(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "release-manifest.json").write_text(
                json.dumps(
                    {
                        "version": VERSION,
                        "python_artifacts": [{"name": "wheel.whl", "sha256": "abc"}],
                    }
                )
            )
            error = http_error(404)
            with (
                patch("scripts.release.registry.fetch_json", side_effect=error),
                self.assertRaisesRegex(RuntimeError, "not all verified"),
            ):
                verify_registry(root, ["pypi"], root / "missing")
            result = json.loads(
                (root / "missing/registry-verification.json").read_text()
            )
            self.assertEqual(result["registries"]["pypi"]["status"], "not-published")
            metadata = {
                "urls": [
                    {
                        "filename": "wheel.whl",
                        "digests": {"sha256": "abc"},
                        "url": "https://registry",
                    }
                ]
            }
            with (
                patch("scripts.release.registry.fetch_json", return_value=metadata),
                patch("scripts.release.registry.download", side_effect=error),
                self.assertRaises(RuntimeError),
            ):
                verify_registry(root, ["pypi"], root / "bad-file")
            result = json.loads(
                (root / "bad-file/registry-verification.json").read_text()
            )
            self.assertEqual(result["registries"]["pypi"]["status"], "failed")

    def test_response_read_timeouts_are_explicit_network_failures(self) -> None:
        with (
            patch(
                "scripts.release.registry.urllib.request.urlopen",
                return_value=TimedOutBody(),
            ),
            self.assertRaisesRegex(RuntimeError, "registry response read timed out"),
        ):
            fetch_json("https://registry/metadata")
        with (
            tempfile.TemporaryDirectory() as directory,
            patch(
                "scripts.release.registry.urllib.request.urlopen",
                return_value=TimedOutBody(),
            ),
            self.assertRaisesRegex(RuntimeError, "registry response read timed out"),
        ):
            download("https://registry/file", Path(directory) / "partial", "abc")

    def test_metadata_and_artifact_timeouts_preserve_both_registry_results(
        self,
    ) -> None:
        for timed_out in ("metadata", "artifact"):
            with (
                self.subTest(timed_out=timed_out),
                tempfile.TemporaryDirectory() as directory,
            ):
                self.check_timeout_preserves_registry_results(
                    Path(directory), timed_out
                )

    def check_timeout_preserves_registry_results(
        self, root: Path, timed_out: str
    ) -> None:
        wheel, core = b"reviewed wheel", b"reviewed core"
        wheel_sha = hashlib.sha256(wheel).hexdigest()
        core_sha = hashlib.sha256(core).hexdigest()
        record = {
            "version": VERSION,
            "python_artifacts": [{"name": "wheel.whl", "sha256": wheel_sha}],
            "core": {"name": core_archive_name(VERSION), "sha256": core_sha},
        }
        (root / "release-manifest.json").write_text(
            json.dumps(record), encoding="utf-8"
        )
        requested = []

        def response(url: str, timeout: float) -> io.BytesIO:
            self.assertEqual(timeout, NETWORK_TIMEOUT)
            requested.append(url)
            parsed = urlsplit(url)
            endpoint = (parsed.hostname, parsed.path.split("/")[1])
            if endpoint == ("pypi.org", "pypi"):
                if timed_out == "metadata":
                    return TimedOutBody()
                return io.BytesIO(
                    json.dumps(
                        {
                            "urls": [
                                {
                                    "filename": "wheel.whl",
                                    "digests": {"sha256": wheel_sha},
                                    "url": "https://registry/wheel",
                                }
                            ]
                        }
                    ).encode("utf-8")
                )
            if url == "https://registry/wheel":
                return TimedOutBody()
            if endpoint == ("crates.io", "api"):
                return io.BytesIO(
                    json.dumps({"version": {"checksum": core_sha}}).encode("utf-8")
                )
            if endpoint == ("static.crates.io", "crates"):
                return io.BytesIO(core)
            raise AssertionError(f"unexpected URL: {url}")

        output = root / "results"
        with (
            patch(
                "scripts.release.registry.urllib.request.urlopen",
                side_effect=response,
            ),
            patch("scripts.release.registry.registry_consumer") as consume,
            self.assertRaisesRegex(RuntimeError, "not all verified"),
        ):
            verify_registry(root, ["pypi", "crates"], output)
        results = json.loads((output / "registry-verification.json").read_text())[
            "registries"
        ]
        self.assertEqual(results["pypi"]["status"], "failed")
        self.assertIn("response read timed out", results["pypi"]["error"])
        self.assertEqual(results["crates"], {"status": "verified", "files": 1})
        self.assertTrue(
            any(url.startswith("https://pypi.org/pypi/") for url in requested)
        )
        self.assertTrue(
            any(url.startswith("https://crates.io/api/") for url in requested)
        )
        consume.assert_called_once_with("crates", output / "crates", record)

    def test_disk_write_timeout_is_not_disguised_as_network_failure(self) -> None:
        with (
            patch(
                "scripts.release.registry.urllib.request.urlopen",
                return_value=io.BytesIO(b"bytes"),
            ),
            patch.object(Path, "open", return_value=TimedOutWriter()),
            self.assertRaisesRegex(TimeoutError, "disk write timed out"),
        ):
            download("https://registry/file", Path("destination"), "abc")

    def test_consumer_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "release-manifest.json").write_text(
                json.dumps(
                    {
                        "version": VERSION,
                        "python_artifacts": [{"name": "wheel.whl", "sha256": "abc"}],
                    }
                )
            )
            metadata = {
                "urls": [
                    {
                        "filename": "wheel.whl",
                        "digests": {"sha256": "abc"},
                        "url": "https://registry",
                    }
                ]
            }
            with (
                patch("scripts.release.registry.fetch_json", return_value=metadata),
                patch("scripts.release.registry.download"),
                patch(
                    "scripts.release.registry.registry_consumer",
                    side_effect=RuntimeError("bad consumer"),
                ),
                self.assertRaises(RuntimeError),
            ):
                verify_registry(root, ["pypi"], root / "failed")
            result = json.loads(
                (root / "failed/registry-verification.json").read_text()
            )
            self.assertEqual(result["registries"]["pypi"]["status"], "failed")
