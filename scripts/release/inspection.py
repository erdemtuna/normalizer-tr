import email.parser
import json
import re
import tarfile
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import IO, NotRequired, TypedDict

from scripts.common import sha, version
from scripts.verification.wheel import inspect_wheel

# The tested CPython matrix; the declared Requires-Python bounds derive from it.
PYTHONS = ("3.11", "3.12", "3.13", "3.14", "3.15")
PLATFORMS = ("windows", "linux", "macos-x64", "macos-arm64")

# The sdist bundles both the core crate and the binding crate.
SDIST_CARGO_MANIFESTS = 2
TOOLCHAIN_FILES = frozenset({"rust-toolchain", "rust-toolchain.toml"})


class PythonArtifact(TypedDict):
    kind: str
    python: NotRequired[str]
    platform: NotRequired[str]


class ArtifactRecord(PythonArtifact):
    name: str
    sha256: str
    bytes: int


def open_member(archive: tarfile.TarFile, member: str | tarfile.TarInfo) -> IO[bytes]:
    stream = archive.extractfile(member)
    if stream is None:
        raise RuntimeError(f"archive member is not a regular file: {member}")
    return stream


def check_members(names: Iterable[str]) -> None:
    for name in names:
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or "\\" in name
            or re.match(r"^[A-Za-z]:", name)
            or ".." in path.parts
            or set(path.parts)
            & {
                ".git",
                "target",
                "__pycache__",
                "integrations",
                ".venv",
                ".pytest_cache",
            }
            or path.suffix.lower() in {".pt", ".wav", ".exe", ".pem", ".key"}
            or path.name.startswith(".env")
            or path.name in {".pypirc", "credentials.toml"}
            # Source builds use the consumer's Rust, not the release pin.
            or path.name in TOOLCHAIN_FILES
        ):
            raise RuntimeError(f"excluded or unsafe release entry: {name}")


def python_requirement() -> frozenset[str]:
    """Return the Requires-Python specifiers that admit exactly `PYTHONS`."""
    major, newest = PYTHONS[-1].split(".")
    return frozenset({f">={PYTHONS[0]}", f"<{major}.{int(newest) + 1}"})


def requirement_parts(requirement: str) -> frozenset[str]:
    return frozenset(part.strip() for part in requirement.split(","))


def check_metadata(data: bytes) -> None:
    metadata = email.parser.Parser().parsestr(data.decode("utf-8"))
    if metadata["Name"] != "normalizer-tr" or metadata["Version"] != version():
        raise RuntimeError("distribution name/version differs from the core")
    requirement = metadata["Requires-Python"]
    if requirement is None or requirement_parts(requirement) != python_requirement():
        raise RuntimeError("Python requirement differs from the tested matrix")
    if metadata.get_all("Requires-Dist"):
        raise RuntimeError("standalone binding acquired a runtime dependency")
    if metadata["License-Expression"] != "Apache-2.0":
        raise RuntimeError("owned license metadata differs")


def wheel_platform(tag: str) -> str:
    if tag == "win_amd64":
        return "windows"
    if "manylinux_2_28_x86_64" in tag.split("."):
        return "linux"
    if re.fullmatch(r"macosx_\d+_\d+_x86_64", tag):
        return "macos-x64"
    if re.fullmatch(r"macosx_\d+_\d+_arm64", tag):
        return "macos-arm64"
    raise RuntimeError(f"unapproved wheel platform tag: {tag}")


def inspect_python(path: Path) -> PythonArtifact:
    if path.suffix == ".whl":
        inspect_wheel(path)
        match = re.fullmatch(
            r"normalizer_tr-(\d+\.\d+\.\d+)-(cp3\d{2})-\2-(.+)\.whl", path.name
        )
        if match is None or match[1] != version():
            raise RuntimeError(f"unexpected wheel filename: {path.name}")
        python = "3." + match[2][3:]
        if python not in PYTHONS:
            raise RuntimeError("wheel targets an unapproved interpreter")
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            check_members(names)
            check_metadata(
                archive.read(next(n for n in names if n.endswith("/METADATA")))
            )
            native = [n for n in names if n.endswith((".pyd", ".so"))]
            if len(native) != 1 or not native[0].startswith("normalizer_tr/_native."):
                raise RuntimeError("expected exactly one native normalizer extension")
        return {"kind": "wheel", "python": python, "platform": wheel_platform(match[3])}
    if path.name == f"normalizer_tr-{version()}.tar.gz":
        with tarfile.open(path) as archive:
            names = archive.getnames()
            check_members(names)
            infos = [n for n in names if n.endswith("/PKG-INFO")]
            if len(infos) != 1:
                raise RuntimeError("expected one source-distribution metadata file")
            with open_member(archive, infos[0]) as stream:
                check_metadata(stream.read())
            if (
                sum(n.endswith("/Cargo.toml") for n in names) < SDIST_CARGO_MANIFESTS
                or not any(n.endswith("/normalizer_tr/__init__.py") for n in names)
                or not any("LICENSE-UNICODE" in n for n in names)
            ):
                raise RuntimeError("sdist lacks the core, binding or required rights")
        return {"kind": "sdist"}
    raise RuntimeError(f"unexpected Python release artifact: {path.name}")


def artifact_record(path: Path) -> ArtifactRecord:
    return {
        "name": path.name,
        "sha256": sha(path),
        "bytes": path.stat().st_size,
        **inspect_python(path),
    }


def inspect(
    directory: Path, python: str | None, platform: str | None, *, sdist: bool
) -> None:
    paths = sorted(directory.iterdir())
    if len(paths) != 1:
        raise RuntimeError("each build job must produce exactly one distribution")
    record = artifact_record(paths[0])
    if sdist:
        if record["kind"] != "sdist":
            raise RuntimeError("expected an sdist")
    elif (
        record["kind"] != "wheel"
        or record["python"] != python
        or record["platform"] != platform
    ):
        raise RuntimeError("built wheel differs from its test job")
    print(json.dumps(record, indent=2))
