import json
import shutil
import tarfile
import tomllib
from pathlib import Path

from scripts.common import (
    ROOT,
    command,
    version,
    write,
)


def prepare(output: Path) -> None:
    release = version(ROOT)
    archive = ROOT / "target" / "package" / f"normalizer-tr-{release}.crate"
    packages = output / "packages"
    packages.mkdir(exist_ok=True)
    archived = packages / archive.name
    shutil.copyfile(archive, archived)
    core = output / "core"
    core.mkdir()
    with tarfile.open(archived) as tar:
        names = tar.getnames()
        if any(
            any(
                part in name.split("/")
                for part in ("bindings", "integrations", "target", "__pycache__")
            )
            or name.endswith((".pt", ".wav", ".whl"))
            for name in names
        ):
            raise RuntimeError("core archive contains excluded content")
        tar.extractall(core, filter="data")
    package = core / f"normalizer-tr-{release}"
    vcs = json.loads((package / ".cargo_vcs_info.json").read_text(encoding="utf-8"))
    if vcs["git"]["sha1"] != command("git", "rev-parse", "HEAD"):
        raise RuntimeError("core archive VCS does not match clean source revision")
    if tomllib.loads((package / "Cargo.toml").read_text(encoding="utf-8"))["package"][
        "publish"
    ] != ["crates-io"]:
        raise RuntimeError("core publication must be restricted to crates.io")
    consumer = output / "rust-consumer"
    (consumer / "src").mkdir(parents=True)
    (consumer / "Cargo.toml").write_text(
        "[workspace]\n"
        '[package]\nname="packaged-consumer"\nversion="0.0.0"\nedition="2024"\npublish=false\n'
        '[features]\ndefault=[]\nserde=["normalizer-tr/serde"]\n'
        f"[dependencies]\nnormalizer-tr={{path='{package.as_posix()}'}}\n",
        encoding="utf-8",
    )
    shutil.copyfile(
        ROOT / "scripts" / "rust" / "core_consumer.rs", consumer / "src" / "lib.rs"
    )
    write(
        output / "prepared.json",
        {
            "package_manifest": str(package / "Cargo.toml"),
            "consumer_manifest": str(consumer / "Cargo.toml"),
        },
    )
