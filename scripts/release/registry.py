import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Iterable, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import Any, NotRequired, Protocol, TypedDict

from scripts.common import (
    PYTHON_CONSUMER_REPORT,
    ROOT,
    JsonMapping,
    sha,
    version,
    write,
)

from .consumers import (
    CHECKOUT,
    ConsumerSources,
    PythonConsumer,
    check_tag_versions,
    detect,
    tag_tree,
)
from .manifest import core_archive_name
from .source import SourceProvenance, check_manifest_provenance

NETWORK_TIMEOUT = 30
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
PUBLICATION_MAX_ATTEMPTS = 5
PUBLICATION_RETRY_DELAY_SECONDS = 5
REGISTRIES = ("pypi", "crates")
# Manifest names become registry URLs and local paths: no separators, drive
# prefixes or leading dots.
SAFE_FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._+-]*")


class RegistryResult(TypedDict):
    status: str
    files: NotRequired[int]
    error: NotRequired[str]


class Readable(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


class MissingRegistryFilesError(RuntimeError):
    def __init__(self, names: Iterable[str]) -> None:
        super().__init__(
            "registry file set differs from the release manifest; missing: "
            + ", ".join(sorted(names))
        )


def check_registry_files(
    expected: Sequence[JsonMapping], published: Sequence[JsonMapping]
) -> dict[str, JsonMapping]:
    actual = {row["name"]: row for row in published}
    wanted = {row["name"]: row for row in expected}
    if len(wanted) != len(expected):
        raise RuntimeError("release manifest contains duplicate filenames")
    if len(actual) != len(published):
        raise RuntimeError(
            "registry file set differs from the release manifest; duplicate filenames"
        )
    unexpected = actual.keys() - wanted.keys()
    if unexpected:
        raise RuntimeError(
            "registry file set differs from the release manifest; unexpected: "
            + ", ".join(sorted(unexpected))
        )
    for name, row in actual.items():
        if row["sha256"] != wanted[name]["sha256"]:
            raise RuntimeError(f"registry checksum differs: {name}")
    missing = wanted.keys() - actual.keys()
    if missing:
        raise MissingRegistryFilesError(missing)
    return actual


def read_response(response: Readable, size: int = -1) -> bytes:
    try:
        return response.read(size)
    except TimeoutError as error:
        raise RuntimeError(f"registry response read timed out: {error}") from error


def fetch_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=NETWORK_TIMEOUT) as response:
        return json.loads(read_response(response))


def pypi_published_files(release: str) -> list[JsonMapping]:
    metadata = fetch_json(f"https://pypi.org/pypi/normalizer-tr/{release}/json")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("urls"), list):
        raise RuntimeError("invalid PyPI registry metadata")
    for row in metadata["urls"]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("filename"), str)
            or not isinstance(row.get("url"), str)
            or not isinstance(row.get("digests"), dict)
            or not isinstance(row["digests"].get("sha256"), str)
        ):
            raise RuntimeError("invalid PyPI registry file metadata")
    return [
        {
            "name": row["filename"],
            "sha256": row["digests"]["sha256"],
            "url": row["url"],
        }
        for row in metadata["urls"]
    ]


def pypi_registry_files(
    expected: Sequence[JsonMapping], release: str, *, wait_for_publication: bool = False
) -> dict[str, JsonMapping]:
    attempts = PUBLICATION_MAX_ATTEMPTS if wait_for_publication else 1
    attempt = 0
    while True:
        attempt += 1
        if wait_for_publication:
            print(
                f"PyPI publication metadata attempt {attempt}/{attempts}",
                file=sys.stderr,
            )
        try:
            return check_registry_files(expected, pypi_published_files(release))
        except (urllib.error.HTTPError, MissingRegistryFilesError) as error:
            if (
                isinstance(error, urllib.error.HTTPError)
                and error.code != HTTPStatus.NOT_FOUND
            ):
                raise
            if not wait_for_publication:
                raise
            print(str(error), file=sys.stderr)
            if attempt == attempts:
                raise
        time.sleep(PUBLICATION_RETRY_DELAY_SECONDS)


def download(url: str, path: Path, expected_sha: str) -> None:
    with (
        urllib.request.urlopen(url, timeout=NETWORK_TIMEOUT) as response,
        path.open("xb") as stream,
    ):
        while chunk := read_response(response, DOWNLOAD_CHUNK_BYTES):
            stream.write(chunk)
    if sha(path) != expected_sha:
        raise RuntimeError(f"downloaded bytes differ from manifest: {path.name}")


def registry_consumer(
    registry: str, directory: Path, record: JsonMapping, consumers: ConsumerSources
) -> None:
    if registry == "pypi" and consumers.python is not None:
        consume_pypi(directory, record, consumers.python)
    elif registry == "crates" and consumers.rust is not None:
        consume_crates(directory, record, consumers.rust)
    else:
        raise RuntimeError(f"no consumer for registry: {registry}")


def consume_pypi(
    directory: Path, record: JsonMapping, consumer: PythonConsumer
) -> None:
    system = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}
    host = system[platform.system()]
    if host == "macos":
        host += (
            "-arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "-x64"
        )
    interpreter = f"{sys.version_info.major}.{sys.version_info.minor}"
    wheels = [
        row
        for row in record["python_artifacts"]
        if row["kind"] == "wheel"
        and row["platform"] == host
        and row["python"] == interpreter
    ]
    if len(wheels) != 1:
        raise RuntimeError("no unique tested wheel matches the consumer host")
    env = directory / "consumer"
    subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            str(directory / wheels[0]["name"]),
        ],
        check=True,
    )
    report_path = directory / PYTHON_CONSUMER_REPORT
    # Archived consumers write into this directory without creating it.
    report_path.parent.mkdir()
    subprocess.run(consumer.command(python, directory), cwd=consumer.cwd, check=True)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["normalizer_id"] != "normalizer-tr/" + record["version"]:
        raise RuntimeError("installed registry consumer identity differs from release")


def consume_crates(directory: Path, record: JsonMapping, source: Path) -> None:
    manifest = directory / "Cargo.toml"
    manifest.write_text(
        "[workspace]\n[package]\nname='registry-consumer'\nversion='0.0.0'\nedition='2024'\npublish=false\n"
        "[lib]\n"
        f"path={json.dumps(source.as_posix())}\n"
        "[features]\ndefault=[]\nserde=['normalizer-tr/serde']\n"
        f"[dependencies]\nnormalizer-tr='={record['version']}'\n",
        encoding="utf-8",
    )
    env = {**os.environ, "CARGO_TARGET_DIR": str(directory / "target")}
    subprocess.run(
        ["cargo", "generate-lockfile", "--manifest-path", str(manifest)],
        env=env,
        check=True,
    )
    lock = tomllib.loads((directory / "Cargo.lock").read_text(encoding="utf-8"))
    packages = [row for row in lock["package"] if row["name"] == "normalizer-tr"]
    if len(packages) != 1 or packages[0]["checksum"] != record["core"]["sha256"]:
        raise RuntimeError(
            "registry consumer did not resolve the reviewed core archive"
        )
    for features in ([], ["--all-features"]):
        subprocess.run(
            [
                "cargo",
                "test",
                "--locked",
                "--manifest-path",
                str(manifest),
                *features,
            ],
            env=env,
            check=True,
        )


def check_manifest_names(record: JsonMapping, registries: Sequence[str]) -> None:
    if "pypi" in registries:
        for row in record["python_artifacts"]:
            name = row["name"]
            if not isinstance(name, str) or not SAFE_FILE_NAME.fullmatch(name):
                raise RuntimeError(f"unsafe release manifest file name: {name!r}")
    if "crates" in registries and record["core"]["name"] != core_archive_name(
        record["version"]
    ):
        raise RuntimeError(
            "release manifest core archive name differs from the release"
        )


def verify_registry(
    directory: Path,
    registries: Sequence[str],
    output: Path,
    *,
    wait_for_publication: bool = False,
    source: SourceProvenance | None = None,
) -> None:
    if wait_for_publication and "pypi" not in registries:
        raise RuntimeError("publication waiting requires the PyPI registry")
    unsupported = sorted(set(registries) - set(REGISTRIES))
    if unsupported:
        raise RuntimeError("unsupported registries: " + ", ".join(unsupported))
    record = json.loads(
        (directory / "release-manifest.json").read_text(encoding="utf-8")
    )
    check_manifest_names(record, registries)
    with tempfile.TemporaryDirectory(prefix="release-consumers-") as scratch:
        consumers = release_consumers(record, registries, source, Path(scratch))
        output.mkdir()
        verify_registries(
            record,
            registries,
            output,
            consumers,
            wait_for_publication=wait_for_publication,
        )


def release_consumers(
    record: JsonMapping,
    registries: Sequence[str],
    source: SourceProvenance | None,
    scratch: Path,
) -> ConsumerSources:
    """Select consumers before any network access or report output.

    With a validated source run, the consumers come from its release tag, so a
    newer branch can verify an earlier release. Otherwise the checkout is the
    release under verification and must carry its version.
    """
    if source is None:
        if record["version"] != version():
            raise RuntimeError(
                "check out the release version before verifying its consumers"
            )
        return detect(ROOT, registries, CHECKOUT)
    check_manifest_provenance(record, source)
    tree = tag_tree(source, scratch)
    check_tag_versions(source.tag, tree, record["version"])
    return detect(tree, registries, source.origin)


def verify_registries(
    record: JsonMapping,
    registries: Sequence[str],
    output: Path,
    consumers: ConsumerSources,
    *,
    wait_for_publication: bool,
) -> None:
    results: dict[str, RegistryResult] = {}
    for registry in registries:
        destination = output / registry
        destination.mkdir()
        found = False
        expected: Sequence[JsonMapping]
        try:
            if registry == "pypi":
                expected = record["python_artifacts"]
                actual = pypi_registry_files(
                    expected,
                    record["version"],
                    wait_for_publication=wait_for_publication,
                )
            elif registry == "crates":
                metadata = fetch_json(
                    f"https://crates.io/api/v1/crates/normalizer-tr/{record['version']}"
                )
                expected = [record["core"]]
                published = [
                    {
                        "name": record["core"]["name"],
                        "sha256": metadata["version"]["checksum"],
                        "url": f"https://static.crates.io/crates/normalizer-tr/{record['core']['name']}",
                    }
                ]
                actual = check_registry_files(expected, published)
            else:
                raise RuntimeError(f"no verifier for registry: {registry}")
            found = True
            for row in expected:
                download(
                    actual[row["name"]]["url"], destination / row["name"], row["sha256"]
                )
            registry_consumer(registry, destination, record, consumers)
            results[registry] = {"status": "verified", "files": len(expected)}
        except urllib.error.HTTPError as error:
            results[registry] = {
                "status": "not-published"
                if error.code == HTTPStatus.NOT_FOUND and not found
                else "failed",
                "error": str(error),
            }
        except (
            urllib.error.URLError,
            RuntimeError,
            subprocess.CalledProcessError,
            json.JSONDecodeError,
        ) as error:
            results[registry] = {"status": "failed", "error": str(error)}
    write(
        output / "registry-verification.json",
        {
            "version": record["version"],
            "consumers": {
                "origin": consumers.origin,
                "python": None if consumers.python is None else consumers.python.entry,
            },
            "registries": results,
        },
    )
    print(json.dumps(results, indent=2))
    if any(row["status"] != "verified" for row in results.values()):
        raise RuntimeError(
            "requested registries are not all verified; see registry-verification.json"
        )
