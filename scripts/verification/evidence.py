import hashlib
import json
import os
import zipfile
from pathlib import Path

from scripts.common import (
    PYTHON_CONSUMER_REPORT,
    ROOT,
    JsonObject,
    command,
    policy_contract_fixture,
    record,
    version,
    write,
)
from scripts.performance.report import (
    POLICIES,
    VERSION,
    admit_native,
    admit_python,
    digest,
    inventory,
    load,
)

from .wheel import wheel

COHORTS = ("short", "medium")

MEASURED_CALLS = 10_000
P95_REGRESSION_LIMIT_NS = 1_000_000
NS_PER_US = 1000
NATIVE_REPETITIONS = 3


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
        (output / PYTHON_CONSUMER_REPORT).read_text(encoding="utf-8")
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
