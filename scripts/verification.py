"""Small stdlib-only helpers for one serial verification workflow; no engine actions."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import socket
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

from .common import (
    ROOT,
    JsonObject,
    command,
    policy_contract_fixture,
    record,
    sha,
    version,
    write,
)
from .performance_report import (
    VERSION,
    admit_native,
    admit_python,
    digest,
    inventory,
    load,
)

if TYPE_CHECKING:
    from collections.abc import Callable

COHORTS = ("short", "medium")
POLICIES = ("preserve", "reject", "fallback")
MEASURED_CALLS = 10_000
P95_REGRESSION_LIMIT_NS = 1_000_000
NS_PER_US = 1000
NATIVE_REPETITIONS = 3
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


def wheel(output: Path) -> Path:
    candidates = list((output / "packages").glob("normalizer_tr-*.whl"))
    if len(candidates) != 1:
        raise RuntimeError("expected one authoritative wheel")
    return inspect_wheel(candidates[0])


def inspect_wheel(path: Path) -> Path:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if any(
            name.startswith("integrations/") or name.endswith((".pt", ".wav"))
            for name in names
        ):
            raise RuntimeError("wheel includes engine/model assets")
        if not any("LICENSE-UNICODE" in name for name in names) or not any(
            "THIRD_PARTY_NOTICES" in name for name in names
        ):
            raise RuntimeError("compiled dependency/owned notices are absent")
        metadata = archive.read(
            next(name for name in names if name.endswith("/METADATA"))
        ).decode()
        if (
            "Requires-Dist: torch" in metadata
            or "Requires-Dist: huggingface" in metadata
        ):
            raise RuntimeError("wheel depends on engine packages")
        identity = archive.read("normalizer_tr/__init__.py").decode()
        if "LEGACY_RULESET_ID" in identity or "ruleset_id" in identity:
            raise RuntimeError("removed selector remains in the wheel facade")
    return path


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


def validate_policy_contract_measurement(value: JsonObject) -> None:
    cases, _ = policy_contract_fixture()
    keys = {f"{cohort}:{policy}" for cohort in COHORTS for policy in POLICIES}
    classes = {
        f"{cohort}:{case['class']}:{policy}"
        for cohort in COHORTS
        for policy in POLICIES
        for case in cases
    }
    if value.get("input_cases") != cases:
        raise RuntimeError(
            "policy-contract measurement inputs differ from reviewed fixture"
        )
    if set(value.get("cohorts", {})) != keys or any(
        cohort["count"] != MEASURED_CALLS for cohort in value["cohorts"].values()
    ):
        raise RuntimeError(
            "policy-contract measurement cohorts are missing or undersampled"
        )
    if set(value.get("per_class_policy", {})) != classes:
        raise RuntimeError("policy-contract measurement class/policy coverage differs")
    for key in keys:
        cohort, policy = key.split(":")
        count = sum(
            row["count"]
            for name, row in value["per_class_policy"].items()
            if name.startswith(cohort + ":") and name.endswith(":" + policy)
        )
        if count != MEASURED_CALLS:
            raise RuntimeError(
                "policy-contract measurement class counts differ from cohort"
            )


def finalize(output: Path) -> None:
    stages = json.loads((output / "stages.json").read_text(encoding="utf-8-sig"))
    if any(stage["status"] != "passed" for stage in stages):
        raise RuntimeError("failed stage cannot become a successful verification")
    head = command("git", "rev-parse", "HEAD")
    if command("git", "status", "--porcelain"):
        raise RuntimeError("final source revision is not clean")
    native: list[JsonObject] = []
    for path in sorted((output / "reports").glob("rust-*.json")):
        value = load(path)
        admitted = admit_native(value)
        if value.get("source_sha") != head:
            raise RuntimeError(
                "native sampler source revision differs from clean source"
            )
        if any(
            cohort["count"] < MEASURED_CALLS
            or cohort["p95_ns"] >= P95_REGRESSION_LIMIT_NS
            for cohort in value["cohorts"].values()
        ):
            raise RuntimeError("warm short/medium Rust p95 regression")
        validate_policy_contract_measurement(value["expanded_coverage_measurement"])
        native.append(
            {
                "file": record(path),
                "cohorts": value["cohorts"],
                "constructor_first_ns": value["constructor_first_process_init_ns"],
                "cached_constructor": value["constructors"],
                "per_class_policy": value["per_class_policy"],
                "large": value["large"],
                "limit_diagnostics": value["limit_diagnostics"],
                "fallback_measurement": value["fallback_measurement"],
                "expanded_coverage_measurement": value["expanded_coverage_measurement"],
                "report_schema_version": VERSION,
                "inventory_sha256": admitted.inventory_sha256,
                "reviewed_recognition_scaling": value["reviewed_recognition_scaling"],
                "supplementary_scaling": value["supplementary_scaling"],
            }
        )
    if len(native) != NATIVE_REPETITIONS:
        raise RuntimeError("expected three measured native repetitions")
    package = output / "core" / f"normalizer-tr-{version()}"
    vcs = json.loads((package / ".cargo_vcs_info.json").read_text(encoding="utf-8"))
    if vcs["git"]["sha1"] != head:
        raise RuntimeError("source and packaged VCS differ")
    installed = json.loads(
        (output / "reports" / "python-consumer.json").read_text(encoding="utf-8")
    )
    authoritative = wheel(output)
    source_distributions = list((output / "packages").glob("normalizer_tr-*.tar.gz"))
    if len(source_distributions) != 1:
        raise RuntimeError("expected one authoritative source distribution")
    with zipfile.ZipFile(authoritative) as zipfile_:
        binary = zipfile_.read(
            next(name for name in zipfile_.namelist() if name.endswith(".pyd"))
        )
        if hashlib.sha256(binary).hexdigest() != installed["native_sha256"]:
            raise RuntimeError(
                "consumer native binary differs from authoritative wheel"
            )
    identity = installed["normalizer_id"]
    python_report = admit_python(load(output / "reports" / "python.json"))
    validate_python_identity(python_report, installed, head)
    validate_policy_contract_measurement(python_report["expanded_coverage_measurement"])
    _, contract_files = policy_contract_fixture()
    contract_hash = hashlib.sha256(
        b"".join(file.read_bytes() for file in contract_files)
    ).hexdigest()
    if python_report["expanded_coverage_measurement"]["input_sha256"] != contract_hash:
        raise RuntimeError("Python policy-contract measurement fixture hash differs")
    if any(
        json.loads(Path(row["file"]["path"]).read_text(encoding="utf-8"))[
            "normalizer_id"
        ]
        != identity
        for row in native
    ):
        raise RuntimeError("measurement/consumer identity mismatch")
    manifest = {
        "schema_version": VERSION,
        "status": "passed",
        "source_head": head,
        "normalizer_id": identity,
        "compiler": command("rustc", "-vV"),
        "cargo": command("cargo", "--version"),
        "build": {
            "profile": "release/bench",
            "features": ["serde"],
            "rustflags": os.environ.get("RUSTFLAGS", ""),
        },
        "host": json.loads((output / "host.json").read_text(encoding="utf-8-sig")),
        "stages": stages,
        "packages": [record(path) for path in sorted((output / "packages").iterdir())],
        "core_archive_vcs": vcs,
        "native_repetitions": native,
        "python_report": record(output / "reports" / "python.json"),
        "python_report_schema_version": VERSION,
        "workload_inventory_sha256": digest(inventory()[0]),
        "corpora": [
            record(ROOT / "benches" / name)
            for name in ("corpus.json", "intent-corpus.json")
        ]
        + [record(file) for file in contract_files],
        "consumer": installed,
        "artifact_files": [
            record(path) for path in sorted((output / "reports").iterdir())
        ],
        "limits": "warm per-cohort p95 only; cold/large/Python/concurrency separate; no native heap instrumentation",
        "scope": {
            "model_actions": False,
            "publication": False,
            "global_settings_changed": False,
        },
    }
    write(output / "manifest.json", manifest)
    lines = [
        f"PASS normalizer {identity}",
        f"Source {head}",
        "Warm Rust p95 regression (<1ms per cohort):",
    ]
    for index, row in enumerate(native, 1):
        lines.append(
            f"  repetition{index}: short {row['cohorts']['short']['p95_ns'] / NS_PER_US:g}us; medium {row['cohorts']['medium']['p95_ns'] / NS_PER_US:g}us"
        )
    lines += [
        "No all-input/cold/Python/audio1ms claim.",
        "Packages, host, tests, class/policy quantiles and exact checksums: manifest.json",
    ]
    with (output / "summary.txt").open("x", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


def validate_python_identity(
    report: JsonObject, installed: JsonObject, head: str
) -> None:
    identity = report["identity"]
    for key in (
        "normalizer_id",
        "native_sha256",
        "native_path",
        "python",
        "implementation",
        "executable",
        "import_path",
        "build_version",
    ):
        if identity[key] != installed.get(key):
            raise RuntimeError(f"installed Python latency identity differs: {key}")
    if identity["source_sha"] != head or identity["tooling_sha"] != head:
        raise RuntimeError("Python latency source/tooling revision differs")


def main() -> None:
    actions: dict[str, Callable[[Path], object]] = {
        "prepare": prepare,
        "wheel": wheel,
        "consume": consume,
        "finalize": finalize,
    }
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=tuple(actions))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    actions[args.action](args.output)


if __name__ == "__main__":
    main()
