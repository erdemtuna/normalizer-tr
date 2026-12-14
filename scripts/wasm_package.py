"""Pack the checked WASM bundle for npm without publishing it."""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from .check_wasm import BINDING, RUNTIME_FILES, TARGET, build_bundle, check_size
from .common import ROOT, command, version, write
from .release_artifacts import check_versions, open_member, preflight

NAME = "normalizer-tr"
REGISTRY = "https://registry.npmjs.org/"
REPOSITORY = "erdemtuna/normalizer-tr"
MANIFEST = "npm-release.json"
STABLE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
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
        if not ref.startswith("refs/tags/v") or not STABLE_VERSION.fullmatch(
            ref.removeprefix("refs/tags/v")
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
    if not isinstance(latest, str) or not STABLE_VERSION.fullmatch(latest):
        raise RuntimeError(
            "npm latest must be an existing stable version before OIDC publication"
        )
    if tuple(map(int, release.split("."))) <= tuple(map(int, latest.split("."))):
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("pack")
    build.add_argument("--wasm-bindgen", default="wasm-bindgen")
    build.add_argument("--output", type=Path, default=ROOT / "target" / "wasm-npm")
    build.add_argument("--tag")
    commands.add_parser("preflight")
    verify = commands.add_parser("verify")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--tag", required=True)
    verify.add_argument("--for-publish", action="store_true")
    registry = commands.add_parser("registry")
    registry.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "pack":
        output = args.output.resolve()
        if args.tag is not None and args.tag != f"v{version()}":
            raise RuntimeError("Manifest requires the matching release tag")
        pack(args.wasm_bindgen, output)
        if args.tag is not None:
            write(output / MANIFEST, release_record(output, args.tag))
    elif args.action == "preflight":
        check_dispatch(
            os.environ["GITHUB_REPOSITORY"],
            os.environ["GITHUB_REF"],
            publish=os.environ["NPM_PUBLISH"] == "true",
            bootstrap=os.environ["NPM_BOOTSTRAP"] == "true",
        )
    elif args.action == "verify":
        record = verify_artifact(args.directory, args.tag)
        if args.for_publish:
            require_newer_than_latest(record["version"])
        print(record["file"])
    else:
        verify_registry(args.directory)


if __name__ == "__main__":
    main()
