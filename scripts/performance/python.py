"""Admit installed-Python sampler reports and their identity records."""

import hashlib
from collections.abc import Sequence
from pathlib import Path

from scripts.common import ROOT, JsonObject, policy_contract_fixture
from scripts.performance.outcomes import validate_snapshots
from scripts.performance.schema import (
    CLOCK_OVERHEAD_SAMPLES,
    COHORT_SAMPLES,
    COHORTS,
    CONCURRENT_SAMPLES,
    CONSTRUCTOR_SAMPLES,
    MEASUREMENTS,
    SHA256_HEX_LENGTH,
    Measurement,
    fail,
    integer,
    object_value,
    report_header,
    string,
    validate_timing,
)
from scripts.performance.workloads import (
    CORPUS_FILES,
    expected_cohorts,
    fixture_cases,
    inventory,
    prepared_inputs,
    python_counts,
)

PYTHON_IDENTITY_FIELDS = (
    "python",
    "implementation",
    "executable",
    "native_path",
    "import_path",
    "build_version",
    "normalizer_id",
    "source_sha",
    "tooling_sha",
)


def admit_python(report: object, root: Path = ROOT) -> JsonObject:
    catalog, _ = inventory(root)
    value = report_header(report, "installed-python", catalog)
    identity = object_value(value.get("identity"), "python.identity")
    for key in PYTHON_IDENTITY_FIELDS:
        string(identity.get(key), f"python.identity.{key}")
    native_hash = string(identity.get("native_sha256"), "python.native_sha256")
    if len(native_hash) != SHA256_HEX_LENGTH or any(
        c not in "0123456789abcdef" for c in native_hash
    ):
        fail("python.native_sha256", "invalid SHA-256")
    if "site-packages" not in identity["import_path"]:
        fail("python.identity", "facade must come from the installed wheel")
    cases = fixture_cases(root)
    contract, files = policy_contract_fixture(root)
    expected_hashes = {
        name: hashlib.sha256((root / "benches" / name).read_bytes()).hexdigest()
        for name in CORPUS_FILES
    }
    if value.get("corpus_sha256") != expected_hashes:
        fail("python", "stale corpus hashes")
    expected_contract_hash = hashlib.sha256(
        b"".join(file.read_bytes() for file in files)
    ).hexdigest()
    if value.get("policy_contract_sha256") != expected_contract_hash:
        fail("python", "stale policy-contract hash")
    if value.get("methods") != catalog["python"]:
        fail("python", "incompatible installed-call methods")
    for measurement in MEASUREMENTS:
        selected = contract if measurement.expanded else cases
        validate_python_measurement(
            value, measurement, selected, identity["normalizer_id"]
        )
    validate_timing(
        value.get("clock_overhead"),
        CLOCK_OVERHEAD_SAMPLES,
        "python.clock",
        allow_zero=True,
    )
    return value


def validate_python_measurement(
    report: JsonObject,
    measurement: Measurement,
    cases: Sequence[JsonObject],
    normalizer_id: str,
) -> None:
    name, policies, expanded = (
        measurement.name,
        measurement.policies,
        measurement.expanded,
    )
    section = object_value(report.get(name), f"python.{name}")
    expected = prepared_inputs(cases, policies, expanded=expanded)
    validate_snapshots(
        section,
        f"python.{name}",
        python=True,
        expected=expected,
        identity=normalizer_id,
    )
    if section.get("order") != list(expected):
        fail(f"python.{name}", "frozen order differs")
    counts = python_counts(cases, policies, expanded=expanded)
    per_class = object_value(section.get("per_class_policy"), f"python.{name}.classes")
    if per_class.keys() != counts.keys():
        fail(f"python.{name}", "class/policy coverage differs")
    for key, count in counts.items():
        validate_timing(per_class[key], count, key)
    cohorts = object_value(section.get("cohorts"), name)
    if cohorts.keys() != expected_cohorts(policies, expanded=expanded):
        fail(name, "cohort coverage differs")
    for key, timing in cohorts.items():
        validate_timing(timing, COHORT_SAMPLES, key)
    if not expanded:
        integer(section.get("constructor_first_ns"), name, 1)
        validate_timing(
            section.get("subsequent_same_process_constructor"),
            CONSTRUCTOR_SAMPLES,
            name,
        )
        threads = object_value(section.get("concurrent"), name, COHORTS)
        for timing in threads.values():
            validate_timing(timing, CONCURRENT_SAMPLES, name)
        if section.get("normalizer_id") != normalizer_id:
            fail(name, "normalizer identity mismatch")
