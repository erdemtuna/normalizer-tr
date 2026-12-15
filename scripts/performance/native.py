"""Admit native sampler reports and their long-input measurements."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.common import ROOT, JsonObject, policy_contract_fixture
from scripts.performance.outcomes import (
    validate_input,
    validate_outcome,
    validate_snapshots,
)
from scripts.performance.schema import (
    CLOCK_OVERHEAD_SAMPLES,
    COHORT_SAMPLES,
    CONSTRUCTOR_SAMPLES,
    DEADLINE_MS,
    DEADLINE_OBSERVATIONS,
    LONG_CALL_SAMPLES,
    MEASUREMENTS,
    NATIVE_METHOD,
    POLICIES,
    PRIMARY_MEASUREMENT,
    PRIMARY_POLICIES,
    Measurement,
    WorkloadKey,
    array,
    digest,
    fail,
    integer,
    label,
    object_value,
    report_header,
    string,
    validate_timing,
)
from scripts.performance.workloads import (
    expected_cohorts,
    fixture_cases,
    inventory,
    prepared_inputs,
    python_counts,
)

POLICY_CASE_METADATA = ("id", "text", "class", "hint")


@dataclass(frozen=True)
class LongRow:
    key: WorkloadKey
    input_sha256: str
    outcome: JsonObject
    timing: JsonObject


@dataclass(frozen=True)
class NativeReport:
    value: JsonObject
    scaling: tuple[LongRow, ...]
    inventory_sha256: str


def native_sections(
    report: JsonObject,
) -> tuple[tuple[tuple[str, ...], object], ...]:
    return (
        (("expanded",), report["expanded_coverage_measurement"]["scaling"]),
        (("large",), report["large"]),
        (("limits",), report["limit_diagnostics"]),
        (("recognition",), report["reviewed_recognition_scaling"]["scaling"]),
        (
            ("scanner", "source-map", "unicode-fallback", "resources"),
            report["supplementary_scaling"],
        ),
    )


def admit_native(report: object, root: Path = ROOT) -> NativeReport:
    catalog, required = inventory(root)
    value = report_header(report, "native", catalog)
    if value.get("method") != NATIVE_METHOD:
        fail("native.method", "sampler methods differ from the frozen method")
    string(value.get("source_sha"), "native.source_sha")
    normalizer_id = string(value.get("normalizer_id"), "native.normalizer_id")
    for name in (
        "fallback_measurement",
        "expanded_coverage_measurement",
        "reviewed_recognition_scaling",
    ):
        object_value(value.get(name), f"native.{name}")
    indexed = admit_native_scaling(value, catalog, normalizer_id)
    if indexed.keys() != required:
        fail(
            "native",
            f"coverage differs: missing={sorted(required - indexed.keys())}, extra={sorted(indexed.keys() - required)}",
        )
    cases = fixture_cases(root)
    contract, _ = policy_contract_fixture(root)
    for measurement in MEASUREMENTS:
        section = (
            value if measurement is PRIMARY_MEASUREMENT else value[measurement.name]
        )
        selected = contract if measurement.expanded else cases
        validate_native_measurement(section, measurement, selected, normalizer_id)
    reported_cases = array(
        value["expanded_coverage_measurement"].get("input_cases"),
        "native.policy_cases",
    )
    if policy_case_metadata(reported_cases) != policy_case_metadata(contract):
        fail("native", "policy fixture coverage differs")
    integer(value.get("constructor_first_process_init_ns"), "native.constructor", 1)
    validate_timing(
        value.get("constructors"), CONSTRUCTOR_SAMPLES, "native.constructors"
    )
    validate_timing(
        value.get("clock_overhead"),
        CLOCK_OVERHEAD_SAMPLES,
        "native.clock",
        allow_zero=True,
    )
    validate_native_deadline(value["reviewed_recognition_scaling"], normalizer_id)
    return NativeReport(value, tuple(indexed.values()), digest(catalog))


def admit_native_scaling(
    report: JsonObject, catalog: JsonObject, normalizer_id: str
) -> dict[WorkloadKey, LongRow]:
    indexed: dict[WorkloadKey, LongRow] = {}
    try:
        sections = native_sections(report)
    except (KeyError, TypeError) as error:
        fail("native", f"missing scaling section {error}")
    for suites, section in sections:
        for item in array(section, "native.scaling"):
            path = "native.scaling"
            row = object_value(
                item,
                path,
                (
                    "suite",
                    "id",
                    "bytes",
                    "policy",
                    "method",
                    "input_fingerprint",
                    "timing",
                    "outcome",
                ),
            )
            key = (
                string(row["suite"], path),
                string(row["id"], path),
                integer(row["bytes"], path),
                row["policy"],
            )
            label(row["policy"], POLICIES, path)
            label(row["suite"], suites, path)
            path = f"native.scaling{key}"
            if key in indexed:
                fail(path, "duplicate workload")
            if row["method"] != catalog["native_long_method"]:
                fail(path, "incompatible long-call method")
            text = validate_input(row["input_fingerprint"], path, row["policy"])
            if len(text.encode("utf-8")) != row["bytes"]:
                fail(path, "input byte identity differs")
            validate_timing(row["timing"], LONG_CALL_SAMPLES, path)
            validate_outcome(row["outcome"], text, path, identity=normalizer_id)
            indexed[key] = LongRow(
                key,
                digest(row["input_fingerprint"]),
                row["outcome"],
                row["timing"],
            )
    return indexed


def native_snapshot_key(key: str, policies: tuple[str, ...]) -> str:
    """Map a prepared ``cohort:id:policy`` key to the native snapshot key."""
    workload = key.split(":", 1)[1]
    return workload if policies == PRIMARY_POLICIES else workload.rsplit(":", 1)[0]


def validate_native_measurement(
    section: JsonObject,
    measurement: Measurement,
    cases: Sequence[JsonObject],
    normalizer_id: str,
) -> None:
    policies, expanded = measurement.policies, measurement.expanded
    expected = prepared_inputs(cases, policies, expanded=expanded, python=False)
    if not expanded:
        expected = {
            native_snapshot_key(key, policies): value for key, value in expected.items()
        }
    validate_snapshots(
        section, "native.snapshots", expected=expected, identity=normalizer_id
    )
    counts = python_counts(cases, policies, expanded=expanded)
    actual = object_value(section.get("per_class_policy"), "native.classes")
    if actual.keys() != counts.keys():
        fail("native.classes", "class/policy coverage differs")
    for key, count in counts.items():
        validate_timing(actual[key], count, key)
    cohorts = object_value(section.get("cohorts"), "native.cohorts")
    if cohorts.keys() != expected_cohorts(policies, expanded=expanded):
        fail("native.cohorts", "cohort coverage differs")
    for timing in cohorts.values():
        validate_timing(timing, COHORT_SAMPLES, "native.cohort")


def policy_case_metadata(cases: Iterable[object]) -> list[JsonObject]:
    return [
        {key: case[key] for key in POLICY_CASE_METADATA if key in case}
        for case in (object_value(case, "native.policy_cases") for case in cases)
    ]


def validate_native_deadline(recognition: JsonObject, normalizer_id: str) -> None:
    text = validate_input(
        recognition.get("deadline_input_fingerprint"), "native.deadline.input"
    )
    if (
        type(recognition.get("deadline_ms")) is not int
        or recognition["deadline_ms"] != DEADLINE_MS
    ):
        fail("native.deadline", "unsupported observation deadline")
    observations = array(recognition.get("electronic_deadline_10ms"), "native.deadline")
    if len(observations) != DEADLINE_OBSERVATIONS:
        fail("native.deadline", "expected three separate observations")
    for item in observations:
        observation = object_value(item, "native.deadline", ("elapsed_ns", "outcome"))
        integer(observation["elapsed_ns"], "native.deadline.elapsed_ns", 1)
        validate_outcome(
            observation["outcome"],
            text,
            "native.deadline",
            deadline=True,
            identity=normalizer_id,
        )
