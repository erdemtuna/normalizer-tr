import itertools
import json
import os
import subprocess
import tarfile
import tomllib
from pathlib import Path

from scripts.common import sha, version, write

from .inspection import PLATFORMS, PYTHONS, artifact_record, check_members, open_member


def core_archive_name(release: str) -> str:
    return f"normalizer-tr-{release}.crate"


def manifest(directory: Path, core_directory: Path, output: Path) -> None:
    artifacts = [artifact_record(path) for path in sorted(directory.iterdir())]
    actual = [
        (record["python"], record["platform"])
        for record in artifacts
        if record["kind"] == "wheel"
    ]
    expected = list(itertools.product(PYTHONS, PLATFORMS))
    if sorted(actual) != sorted(expected):
        raise RuntimeError("release wheel matrix is missing, duplicated or unexpected")
    if sum(record["kind"] == "sdist" for record in artifacts) != 1:
        raise RuntimeError("release requires exactly one tested sdist")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    core = list(core_directory.glob(core_archive_name(version())))
    if len(core) != 1:
        raise RuntimeError("expected one core archive")
    with tarfile.open(core[0]) as archive:
        names = archive.getnames()
        check_members(names)
        with open_member(
            archive, next(n for n in names if n.endswith(".cargo_vcs_info.json"))
        ) as stream:
            vcs = json.load(stream)
        with open_member(archive, f"normalizer-tr-{version()}/Cargo.toml") as stream:
            metadata = tomllib.loads(stream.read().decode("utf-8"))
        if vcs["git"]["sha1"] != head or metadata["package"]["publish"] != [
            "crates-io"
        ]:
            raise RuntimeError("core archive provenance/publication target differs")
    write(
        output,
        {
            "schema_version": 1,
            "version": version(),
            "source_head": head,
            "workflow_run_id": os.environ.get("GITHUB_RUN_ID"),
            "python_artifacts": artifacts,
            "core": {
                "name": core[0].name,
                "sha256": sha(core[0]),
                "bytes": core[0].stat().st_size,
                "vcs": vcs,
            },
            "matrix": {"python": PYTHONS, "platforms": PLATFORMS},
            "rust_toolchain": "1.99.0",
            "linux_baseline": "glibc 2.28 / manylinux_2_28",
        },
    )


def verify(directory: Path, tag: str) -> None:
    record = json.loads(
        (directory / "release-manifest.json").read_text(encoding="utf-8")
    )
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if (
        tag != "v" + version()
        or record["version"] != version()
        or record["source_head"] != head
    ):
        raise RuntimeError("release tag, version or source revision differs")
    paths = sorted((directory / "dist").iterdir())
    actual = [artifact_record(path) for path in paths]
    if actual != record["python_artifacts"]:
        raise RuntimeError("publish artifacts differ from the verified build set")
    core = directory / "target" / "release-core" / record["core"]["name"]
    if sha(core) != record["core"]["sha256"]:
        raise RuntimeError("core archive differs from the verified build")
    print(f"Verified {len(actual)} Python artifacts and core at {head}")
