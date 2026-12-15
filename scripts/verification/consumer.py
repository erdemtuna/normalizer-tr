import importlib.util
import json
import platform
import shutil
import socket
import sys
import tarfile
import tomllib
from pathlib import Path
from typing import NoReturn

from scripts.common import (
    ROOT,
    command,
    sha,
    version,
    write,
)
from scripts.performance.schema import POLICIES

CONSUMER_FALLBACKS = 2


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


def _network_disabled(*_args: object, **_kwargs: object) -> NoReturn:
    raise RuntimeError("network disabled for consumer")


def consume(output: Path) -> None:
    # The wheel is installed only for this stage; other actions run without it.
    import normalizer_tr  # noqa: PLC0415 - optional until the consumer stage
    from normalizer_tr import _native  # noqa: PLC0415 - optional until the consumer stage

    if (
        importlib.util.find_spec("torch") is not None
        or importlib.util.find_spec("huggingface_hub") is not None
    ):
        raise RuntimeError("fresh binding consumer must not require engine packages")
    if "site-packages" not in normalizer_tr.__file__:
        raise RuntimeError("consumer imported source tree instead of installed wheel")
    # Poison socket construction for the rest of this consumer process.
    socket.socket = _network_disabled  # type: ignore[misc, assignment]
    normalizer = normalizer_tr.Normalizer()
    if normalizer.normalize("25 TL").normalized_text != "yirmi beş Türk lirası":
        raise RuntimeError("installed-wheel IO differs")
    for policy in POLICIES:
        for text, expected in (
            ("1 234,50TL", "bin iki yüz otuz dört Türk lirası elli kuruş"),
            ("5°C", "beş derece Santigrat"),
            ("ABC", "ABC"),
            ("tarih 03/04/2026", "tarih üç Nisan iki bin yirmi altı"),
            ("CHP ve AKP", "ce he pe ve a ke pe"),
            ("SGK'ya", "se ge kaya"),
            ("PDF'ten", "pe de eften"),
            ("CHP,AKP:", "ce he pe,a ke pe:"),
            ("Claude'a", "kloda"),
            ("ChatGPT", "çet ci pi ti"),
            ("GitHub Copilot", "git hab ko paylıt"),
            ("25kg;CHP,AKP", "yirmi beş kilogram;ce he pe,a ke pe"),
            ("Claude,Hugging Face,UNKNOWN", "Claude,Hugging Face,UNKNOWN"),
            ("90 km/sa", "doksan kilometre saat"),
            ("600 TL'dir", "altı yüz Türk lirasıdır"),
            ("2026/12/31", "otuz bir Aralık iki bin yirmi altı"),
            ("13:00-17:00 arasında", "on üç ile on yedi arasında"),
            ("2 x 5kg", "iki çarpı beş kilogram"),
            ("adres No:5 2 x 3 Kat:3", "adres numara beş iki çarpı üç kat üç"),
        ):
            result = normalizer.normalize(text, ambiguity_policy=policy)
            if (
                result.normalized_text != expected
                or not result.complete
                or result.fallback_used
            ):
                raise RuntimeError("installed-wheel primary policy contract differs")
    fallback = normalizer.normalize("AB12; hello🙂", ambiguity_policy="fallback")
    if (
        fallback.normalized_text != "a be bir iki; hello gülümseyen yüz"
        or not fallback.complete
        or fallback.issues
        or not fallback.fallback_used
        or len(fallback.fallbacks) != CONSUMER_FALLBACKS
    ):
        raise RuntimeError("installed-wheel fallback IO differs")
    if hasattr(normalizer_tr, "LEGACY_RULESET_ID"):
        raise RuntimeError("removed public selector is still exported")
    write(
        output / "reports" / "python-consumer.json",
        {
            "normalizer_id": normalizer.normalizer_id,
            "native_sha256": sha(Path(_native.__file__)),
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": str(Path(sys.executable).resolve()),
            "native_path": str(Path(_native.__file__).resolve()),
            "build_version": normalizer_tr.BUILD_VERSION,
            "import_path": str(Path(normalizer_tr.__file__).resolve()),
            "network_used": False,
            "engine_required": False,
        },
    )
