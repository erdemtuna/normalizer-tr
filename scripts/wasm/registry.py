"""Check npm release eligibility, tarball identity and registry contents."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from scripts.common import ROOT, command, parse_stable_version, version
from scripts.release.preflight import check_versions, preflight

NAME = "normalizer-tr"
REGISTRY = "https://registry.npmjs.org/"
REPOSITORY = "erdemtuna/normalizer-tr"
MANIFEST = "npm-release.json"


def npm(
    *args: str,
    cwd: Path | str = ROOT,
    check: bool = True,
    capture_output: bool = False,
) -> subprocess.CompletedProcess[str]:
    executable = "npm.cmd" if os.name == "nt" else "npm"
    return subprocess.run(
        [executable, *args],
        cwd=cwd,
        check=check,
        capture_output=capture_output,
        text=True,
    )


def digests(archive: Path) -> dict[str, str]:
    contents = archive.read_bytes()
    return {
        "sha256": hashlib.sha256(contents).hexdigest(),
        "integrity": "sha512-"
        + base64.b64encode(hashlib.sha512(contents).digest()).decode("ascii"),
    }


def release_record(directory: Path, tag: str) -> dict[str, str]:
    release = version()
    archive = directory / f"{NAME}-{release}.tgz"
    return {
        "name": NAME,
        "version": release,
        "file": archive.name,
        "source_sha": command("git", "rev-parse", "HEAD"),
        "tag": tag,
        **digests(archive),
    }


def verify_artifact(directory: Path, tag: str) -> dict[str, str]:
    saved = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    expected = release_record(directory, tag)
    if saved != expected or tag != f"v{expected['version']}":
        raise RuntimeError(
            "npm tarball, source and release tag do not match the manifest"
        )
    return expected


def check_dispatch(
    repository: str, ref: str, *, publish: bool, bootstrap: bool
) -> None:
    if publish and bootstrap:
        raise RuntimeError("Select either bootstrap or publish, not both")
    if ref.startswith("refs/tags/"):
        if repository != REPOSITORY:
            raise RuntimeError("npm releases require the upstream repository")
        if not ref.startswith("refs/tags/v") or (
            parse_stable_version(ref.removeprefix("refs/tags/v")) is None
        ):
            raise RuntimeError("npm releases require a stable vMAJOR.MINOR.PATCH tag")
        preflight(ref.removeprefix("refs/tags/"), repository)
    elif publish or bootstrap:
        raise RuntimeError(
            "npm bootstrap and publication require the matching release tag"
        )
    else:
        check_versions()


def npm_metadata(package: str, field: str) -> object:
    result = npm(
        "view",
        package,
        field,
        "--json",
        "--prefer-online",
        "--fetch-retries=0",
        "--registry",
        REGISTRY,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"Cannot read npm metadata for {package}:\n{result.stderr.strip()}"
        )
    return json.loads(result.stdout) if result.stdout.strip() else None


def require_newer_than_latest(release: str) -> None:
    latest = npm_metadata(NAME, "dist-tags.latest")
    current = parse_stable_version(release)
    published = parse_stable_version(latest) if isinstance(latest, str) else None
    if current is None:
        raise RuntimeError(f"npm release {release} must be a stable version")
    if published is None:
        raise RuntimeError(
            "npm latest must be an existing stable version before OIDC publication"
        )
    if current <= published:
        raise RuntimeError(
            f"npm release {release} must be newer than latest ({latest})"
        )


def verify_registry(directory: Path) -> None:
    record = verify_artifact(directory, f"v{version()}")
    package = f"{NAME}@{record['version']}"
    if npm_metadata(package, "dist.integrity") != record["integrity"]:
        raise RuntimeError(
            f"Registry integrity differs from the release manifest for {package}"
        )
    with tempfile.TemporaryDirectory(prefix="verify-npm-") as work:
        npm(
            "pack",
            package,
            "--ignore-scripts",
            "--registry",
            REGISTRY,
            "--cache",
            str(Path(work) / "cache"),
            cwd=work,
        )
        if digests(Path(work) / record["file"]) != {
            key: record[key] for key in ("sha256", "integrity")
        }:
            raise RuntimeError(
                f"Registry archive differs from the release archive for {package}"
            )
    print(f"Verified the published npm tarball for {package}")
