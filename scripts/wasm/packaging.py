"""Pack the checked WASM bundle for npm without publishing it."""

import json
import shutil
import tarfile
import tempfile
import tomllib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from scripts.common import ROOT, command, version, write
from scripts.release.inspection import open_member
from scripts.release.preflight import check_versions

from .bundle import BINDING, RUNTIME_FILES, TARGET, build_bundle, check_size
from .registry import NAME, REGISTRY, npm

NPM_SOURCE = BINDING / "npm"
BROWSER_FILES = (*RUNTIME_FILES, "index.d.mts")
GENERATED_FILES = {
    "normalizer_tr.js",
    "normalizer_tr.d.ts",
    "normalizer_tr_bg.wasm",
    "normalizer_tr_bg.wasm.d.ts",
}
STDLIB = (
    "rust-std-"
    + tomllib.loads((ROOT / "rust-toolchain.toml").read_text(encoding="utf-8"))[
        "toolchain"
    ]["channel"]
)
DUAL_LICENSE = ("LICENSE-APACHE", "LICENSE-MIT")
LICENSE_FILES = {
    "aho-corasick": ("COPYING", "LICENSE-MIT", "UNLICENSE"),
    "cfg-if": DUAL_LICENSE,
    "itoa": DUAL_LICENSE,
    "memchr": ("COPYING", "LICENSE-MIT", "UNLICENSE"),
    "regex": DUAL_LICENSE,
    "regex-automata": DUAL_LICENSE,
    "regex-syntax": DUAL_LICENSE,
    "serde": DUAL_LICENSE,
    "serde_core": DUAL_LICENSE,
    "serde_json": DUAL_LICENSE,
    "tinyvec": ("LICENSE-APACHE.md", "LICENSE-MIT.md", "LICENSE-ZLIB.md"),
    "unicode-ident": (*DUAL_LICENSE, "LICENSE-UNICODE"),
    "unicode-normalization": (*DUAL_LICENSE, "LICENSE-UNICODE"),
    "unicode-segmentation": DUAL_LICENSE,
    "wasm-bindgen": DUAL_LICENSE,
    "wasm-bindgen-shared": DUAL_LICENSE,
    "zmij": ("LICENSE-MIT",),
}
WASM_HEADER = b"\x00asm\x01\x00\x00\x00"


def license_sources() -> Iterator[tuple[str, Path]]:
    metadata = json.loads(
        command(
            "cargo",
            "metadata",
            "--locked",
            "--format-version",
            "1",
            "--filter-platform",
            TARGET,
        )
    )
    packages = {(item["name"], item["version"]): item for item in metadata["packages"]}
    graph = command(
        "cargo",
        "tree",
        "--locked",
        "-p",
        "normalizer-tr-wasm",
        "--target",
        TARGET,
        "--edges",
        "normal,no-proc-macro",
        "--prefix",
        "none",
        "--format",
        "{p}",
        "--no-dedupe",
        "--color",
        "never",
    )
    target_packages = {
        (name, release.removeprefix("v"))
        for name, release, *_ in (line.split() for line in graph.splitlines())
        if name not in ("normalizer-tr", "normalizer-tr-wasm")
    }
    if {name for name, _ in target_packages} != LICENSE_FILES.keys():
        raise RuntimeError(
            "WASM runtime dependency set changed; review its license inventory"
        )
    for name, release in sorted(target_packages):
        source = Path(packages[name, release]["manifest_path"]).parent
        for filename in LICENSE_FILES[name]:
            yield f"licenses/{name}-{release}/{filename}", source / filename
    for filename in (*DUAL_LICENSE, "COPYRIGHT-library.html"):
        asset = f"licenses/{STDLIB}/{filename}"
        yield asset, BINDING.parent / "python" / asset


def stage(bundle: Path, directory: Path) -> dict[str, Any]:
    licenses = dict(license_sources())
    sources = {
        **{name: bundle / name for name in BROWSER_FILES},
        "node.mjs": BINDING / "js" / "node.mjs",
        "README.md": NPM_SOURCE / "README.md",
        "LICENSE": ROOT / "LICENSE",
        "THIRD_PARTY_NOTICES.md": ROOT / "THIRD_PARTY_NOTICES.md",
        **licenses,
    }
    for relative, source in sources.items():
        destination = directory / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    manifest: dict[str, Any] = json.loads(
        (NPM_SOURCE / "package.template.json").read_text(encoding="utf-8")
    )
    if manifest.keys() & {
        "dependencies",
        "devDependencies",
        "optionalDependencies",
        "peerDependencies",
        "bundledDependencies",
        "bundleDependencies",
        "scripts",
    }:
        raise RuntimeError(
            "The WASM npm package must not declare dependencies or lifecycle scripts"
        )
    manifest["version"] = version()
    manifest["files"] = sorted(sources)
    write(directory / "package.json", manifest)
    return manifest


def inspect(archive: Path, manifest: Mapping[str, Any]) -> None:
    expected = {
        "package/package.json",
        *(f"package/{file}" for file in manifest["files"]),
    }
    with tarfile.open(archive, "r:gz") as package:
        members = package.getmembers()
        names = {member.name for member in members}
        if (
            names != expected
            or len(members) != len(expected)
            or not all(member.isfile() for member in members)
        ):
            raise RuntimeError(
                f"Unexpected npm tarball contents: {sorted(names ^ expected)}"
            )
        with open_member(package, "package/package.json") as stream:
            actual = json.load(stream)
        if actual != manifest:
            raise RuntimeError(
                "npm tarball manifest does not match the reviewed manifest"
            )
        for member in members:
            if member.name.endswith("_bg.wasm"):
                with open_member(package, member) as stream:
                    if stream.read(len(WASM_HEADER)) != WASM_HEADER:
                        raise RuntimeError("Invalid WebAssembly header in npm tarball")


def pack(binder: str, output: Path, checked_bundle: Path | None = None) -> Path:
    check_versions()
    output.mkdir(parents=True, exist_ok=True)
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    archive = output / f"{NAME}-{version()}.tgz"
    if archive.exists():
        raise FileExistsError(archive)
    with tempfile.TemporaryDirectory(prefix="wasm-package-", dir=target) as temporary:
        work = Path(temporary)
        bundle = checked_bundle
        if bundle is None:
            bundle = work / "bundle"
            build_bundle(binder, target, bundle)
            check_size(bundle)
        unexpected = {
            entry.name for entry in (bundle / "generated").iterdir()
        } - GENERATED_FILES
        if unexpected:
            raise RuntimeError(
                f"Review new wasm-bindgen assets before packaging: {sorted(unexpected)}"
            )
        directory = work / "npm"
        manifest = stage(bundle, directory)
        result = npm(
            "pack",
            "--json",
            "--ignore-scripts",
            "--registry",
            REGISTRY,
            cwd=directory,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"npm pack failed:\n{result.stderr.strip()}\n{result.stdout.strip()}"
            )
        (record,) = json.loads(result.stdout)
        if record["filename"] != archive.name:
            raise RuntimeError("npm produced an unexpected archive filename")
        staged = directory / archive.name
        inspect(staged, manifest)
        shutil.move(staged, archive)
        print(
            f"Packed {archive} ({record['size']:,} bytes; {record['integrity']})",
            flush=True,
        )
    return archive
