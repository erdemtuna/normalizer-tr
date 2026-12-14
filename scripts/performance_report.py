"""Strict, development-only native and installed-Python report admission."""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from .common import ROOT, policy_contract_fixture

# Reports are parsed JSON whose shape is checked at runtime by the validators.
JsonObject = dict[str, Any]
WorkloadKey = tuple[str, str, int, str]

VERSION = 2
INVENTORY_PATH = Path("benches") / "latency" / "workload_inventory.json"
POLICIES = ("preserve", "reject", "fallback")
PRIMARY_POLICIES = ("preserve", "reject")
FALLBACK_POLICIES = ("fallback",)
COHORTS = ("short", "medium")
QUANTILES = ("p50_ns", "p95_ns", "p99_ns", "max_ns")
COHORT_SAMPLES = 10_000
WARMUP_CALLS = 2_000
CONSTRUCTOR_SAMPLES = 100
LONG_CALL_SAMPLES = 100
CONCURRENT_SAMPLES = 1_000
CONCURRENT_WORKERS = 8
CLOCK_OVERHEAD_SAMPLES = 10_000
DEADLINE_MS = 10
DEADLINE_OBSERVATIONS = 3
SHA256_HEX_LENGTH = 64
UTF8_CONTINUATION_MASK = 0xC0
UTF8_CONTINUATION_BITS = 0x80
NATIVE_METHOD = {
    "samples_per_cohort": COHORT_SAMPLES,
    "warmup_per_cohort": WARMUP_CALLS,
    "timing": "Instant per call; validation mapping recognition rendering owned result disposal included",
    "order": "deterministic corpus order alternating preserve/reject",
    "outliers": "all retained; no overhead subtraction",
}
PYTHON_METHOD = {
    "sequential_samples": COHORT_SAMPLES,
    "warmup_calls": WARMUP_CALLS,
    "constructor_samples": CONSTRUCTOR_SAMPLES,
    "concurrent_samples": CONCURRENT_SAMPLES,
    "workers": CONCURRENT_WORKERS,
    "sequential_method": "public-invoke-error-conversion-disposal",
    "concurrent_method": "public-invoke-gil-wait-no-executor-queue-no-disposal",
}
PREFIX = (
    "Bu sentetik paragraf kaynak metnin ve miktarların birlikte okunmasını kontrol eder. "
    * 4
)
KINDS = (
    "Verbatim",
    "Unresolved",
    "Cardinal",
    "Ordinal",
    "Decimal",
    "Digits",
    "Percent",
    "Money",
    "Unit",
    "Date",
    "Time",
    "Abbreviation",
    "Range",
    "Telephone",
    "Iban",
    "Roman",
    "Electronic",
    "Symbol",
    "Fallback",
    "Pronunciation",
)
HINT_KINDS = (
    "Cardinal",
    "Digits",
    "Date",
    "Time",
    "Ordinal",
    "Roman",
    "Range",
    "Telephone",
    "Electronic",
)
CATEGORIES = (
    "Ambiguous",
    "InvalidExpression",
    "ProtectedIdentifier",
    "Unsupported",
    "UnknownAbbreviation",
)
CLASSES = (
    "Number",
    "Date",
    "Time",
    "Percent",
    "Quantity",
    "Abbreviation",
    "Identifier",
    "Roman",
    "Electronic",
    "Expression",
    "Symbol",
    "Pronunciation",
)
REASONS = (
    "MissingIntent",
    "LeadingZeroes",
    "InvalidForm",
    "ProtectedIdentifier",
    "UnsupportedForm",
    "UnapprovedAbbreviation",
    "UnhandledSymbol",
)
STRATEGIES = (
    "PreferredNumber",
    "PreferredDate",
    "PreferredTime",
    "SurfaceDate",
    "SurfaceTime",
    "Literal",
    "UnicodeCodePoint",
)
PYTHON_LABELS: dict[tuple[str, ...], tuple[str, ...]] = {
    values: tuple(re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower() for value in values)
    for values in (KINDS, HINT_KINDS, CATEGORIES, CLASSES, REASONS, STRATEGIES)
}
NATIVE_POLICY_LABELS = ("Preserve", "Reject", "Fallback")
NATIVE_LIMITS = ("Input", "Hints", "Candidates", "Result")
NATIVE_PLAIN_ERRORS = ("InvalidInput", "InvalidHint", "Cancelled")
PYTHON_ERRORS = (
    "invalid_input",
    "invalid_hint",
    "unresolved",
    "limit_exceeded",
    "cancelled",
)
PYTHON_LIMITS = ("input", "hints", "candidates", "result")
CORPUS_FILES = ("corpus.json", "intent-corpus.json")
POLICY_CASE_METADATA = ("id", "text", "class", "hint")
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


@dataclass(frozen=True)
class Measurement:
    """A frozen measurement section: its report field and prepared cohorts."""

    name: str
    policies: tuple[str, ...]
    expanded: bool


PRIMARY_MEASUREMENT = Measurement("measurement", PRIMARY_POLICIES, expanded=False)
MEASUREMENTS = (
    PRIMARY_MEASUREMENT,
    Measurement("fallback_measurement", FALLBACK_POLICIES, expanded=False),
    Measurement("expanded_coverage_measurement", POLICIES, expanded=True),
)


def fail(path: str, message: str) -> NoReturn:
    raise RuntimeError(f"{path}: {message}")


def pairs(items: list[tuple[str, Any]]) -> JsonObject:
    value: JsonObject = {}
    for key, item in items:
        if key in value:
            fail("JSON", f"duplicate object key {key!r}")
        value[key] = item
    return value


def load(path: str | Path) -> Any:
    try:
        return json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=pairs,
            parse_constant=lambda value: fail("JSON", f"non-finite number {value}"),
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        fail(str(path), str(error))


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


def object_value(
    value: object, path: str, fields: Collection[str] | None = None
) -> JsonObject:
    if not isinstance(value, dict):
        fail(path, "expected object")
    if fields is not None and set(value) != set(fields):
        fail(path, f"expected fields {sorted(fields)}, got {sorted(value)}")
    return value


def array(value: object, path: str) -> list[Any]:
    if not isinstance(value, list):
        fail(path, "expected array")
    return value


def integer(value: object, path: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        fail(path, f"expected integer >= {minimum}")
    return value


def string(value: object, path: str, *, nonempty: bool = True) -> str:
    if not isinstance(value, str) or (nonempty and not value):
        fail(path, "expected string")
    try:
        value.encode("utf-8")
    except UnicodeError:
        fail(path, "invalid UTF-8 string")
    return value


def boolean(value: object, path: str) -> bool:
    if type(value) is not bool:
        fail(path, "expected bool")
    return value


def labels(values: tuple[str, ...], *, python: bool) -> tuple[str, ...]:
    return PYTHON_LABELS[values] if python else values


def label(value: object, values: Collection[str], path: str) -> None:
    if value not in values:
        fail(path, f"unsupported label {value!r}")


def validate_timing(
    row: object,
    count: int | None = None,
    path: str = "timing",
    *,
    allow_zero: bool = False,
) -> None:
    timing = object_value(row, path, ("count", *QUANTILES))
    values = [
        integer(timing[key], f"{path}.{key}", 0 if allow_zero else 1)
        for key in QUANTILES
    ]
    actual = integer(timing["count"], f"{path}.count", 1)
    if values != sorted(values) or (count is not None and count != actual):
        fail(path, "invalid or undersampled timing")


def inventory(root: Path = ROOT) -> tuple[JsonObject, set[WorkloadKey]]:
    value = object_value(
        load(root / INVENTORY_PATH),
        "inventory",
        (
            "schema_version",
            "native_long_method",
            "native_method",
            "python_method",
            "native",
            "python",
        ),
    )
    if (
        type(value.get("schema_version")) is not int
        or value["schema_version"] != VERSION
    ):
        fail("inventory", "unsupported format; regenerate with current instrumentation")
    for key, expected in (
        ("native_long_method", "instant-full-call-disposal-100-no-warmup-v1"),
        ("native_method", "instant-frozen-cohorts-v1"),
        ("python_method", "perf-counter-installed-frozen-v1"),
    ):
        if value[key] != expected:
            fail(f"inventory.{key}", "unsupported frozen method")
    method = object_value(value.get("python"), "inventory.python", PYTHON_METHOD)
    for key in (
        "sequential_samples",
        "warmup_calls",
        "constructor_samples",
        "concurrent_samples",
        "workers",
    ):
        integer(method[key], f"inventory.python.{key}", 1)
    if value.get("python") != PYTHON_METHOD:
        fail("inventory.python", "unsupported frozen installed-call methodology")
    keys: list[WorkloadKey] = []
    for group in array(value.get("native"), "inventory.native"):
        fields = object_value(
            group, "inventory.group", ("suite", "ids", "bytes", "policies")
        )
        suite = string(fields["suite"], "inventory.suite")
        for case_id in array(fields["ids"], "inventory.ids"):
            case = string(case_id, "inventory.id")
            for size in array(fields["bytes"], "inventory.bytes"):
                size_bytes = integer(size, "inventory.bytes")
                for policy in array(fields["policies"], "inventory.policies"):
                    label(policy, POLICIES, "inventory.policy")
                    keys.append((suite, case, size_bytes, policy))
    if not keys or len(keys) != len(set(keys)):
        fail("inventory", "empty or duplicate workload coverage")
    return value, set(keys)


def report_header(report: object, kind: str, catalog: JsonObject) -> JsonObject:
    value = object_value(report, kind)
    if (
        type(value.get("schema_version")) is not int
        or value["schema_version"] != VERSION
    ):
        fail(kind, "unsupported report format; regenerate native and Python reports")
    if value.get("report_kind") != kind:
        fail(kind, "wrong report kind")
    if value.get("workload_inventory") != catalog:
        fail(kind, "workload inventory differs; use a common instrumented reference")
    expected = catalog["native_method" if kind == "native" else "python_method"]
    if value.get("method_id") != expected:
        fail(kind, "unsupported measurement method")
    return value


def coordinates(
    record: JsonObject, source_bytes: bytes, path: str, *, python: bool = False
) -> tuple[int, int]:
    if python:
        start_value, end_value = record["start_byte"], record["end_byte"]
    else:
        bounds = object_value(record["range"], f"{path}.range", ("start", "end"))
        start_value, end_value = bounds["start"], bounds["end"]
    start = integer(start_value, f"{path}.start")
    end = integer(end_value, f"{path}.end")
    if not start < end <= len(source_bytes):
        fail(path, "invalid original UTF-8 range")
    for endpoint in (start, end):
        if (
            endpoint < len(source_bytes)
            and source_bytes[endpoint] & UTF8_CONTINUATION_MASK
            == UTF8_CONTINUATION_BITS
        ):
            fail(path, "output endpoint splits an original UTF-8 scalar")
    return start, end


def diagnostics(
    records: object,
    source_bytes: bytes,
    path: str,
    *,
    python: bool = False,
    fallback: bool = False,
) -> None:
    previous = 0
    range_fields = ("start_byte", "end_byte") if python else ("range",)
    fields = (
        ("attempted_class", "reason", "original_category", "strategy")
        if fallback
        else ("category", "explanation")
    )
    for index, item in enumerate(array(records, path)):
        location = f"{path}[{index}]"
        record = object_value(item, location, (*range_fields, *fields))
        start, previous_end = coordinates(record, source_bytes, location, python=python)
        if start < previous:
            fail(location, "diagnostic ranges overlap or are unordered")
        previous = previous_end
        if fallback:
            label(record["attempted_class"], labels(CLASSES, python=python), location)
            label(record["reason"], labels(REASONS, python=python), location)
            label(record["strategy"], labels(STRATEGIES, python=python), location)
            if record["original_category"] is not None:
                label(
                    record["original_category"],
                    labels(CATEGORIES, python=python),
                    location,
                )
        else:
            label(record["category"], labels(CATEGORIES, python=python), location)
            string(record["explanation"], location)


def validate_outcome(  # noqa: PLR0913 - keyword-only flags select schema and admission mode
    value: object,
    text: str,
    path: str,
    *,
    python: bool = False,
    deadline: bool = False,
    identity: str | None = None,
) -> None:
    outcome = object_value(value, path)
    source_bytes = text.encode("utf-8")
    if "result" in outcome:
        object_value(outcome, path, ("result",))
        validate_result(
            outcome["result"], source_bytes, path, python=python, identity=identity
        )
    elif python:
        validate_python_error(outcome, source_bytes, path, deadline=deadline)
    else:
        validate_native_error(outcome, source_bytes, path, deadline=deadline)


def validate_result(
    value: object,
    source_bytes: bytes,
    path: str,
    *,
    python: bool,
    identity: str | None,
) -> None:
    result = object_value(
        value,
        f"{path}.result",
        (
            "normalized_text",
            "locale",
            "normalizer_id",
            "complete",
            "segments",
            "issues",
            "fallbacks",
            "fallback_used",
        ),
    )
    for name in ("normalized_text", "locale", "normalizer_id"):
        string(result[name], f"{path}.{name}", nonempty=name != "normalized_text")
    if identity is not None and result["normalizer_id"] != identity:
        fail(path, "snapshot normalizer identity mismatch")
    for name in ("complete", "fallback_used"):
        boolean(result[name], f"{path}.{name}")
    segments = array(result["segments"], f"{path}.segments")
    ranges = ("start_byte", "end_byte") if python else ("range",)
    previous = 0
    for index, item in enumerate(segments):
        location = f"{path}.segments[{index}]"
        segment = object_value(item, location, (*ranges, "kind", "text", "rule_id"))
        start, end = coordinates(segment, source_bytes, location, python=python)
        if start != previous:
            fail(location, "segments do not form ordered original-source partition")
        previous = end
        label(segment["kind"], labels(KINDS, python=python), location)
        string(segment["text"], location, nonempty=False)
        string(segment["rule_id"], location)
    if previous != len(source_bytes) or (source_bytes and not segments):
        fail(path, "missing source partition")
    if "".join(segment["text"] for segment in segments) != result["normalized_text"]:
        fail(path, "segment text differs from normalized text")
    diagnostics(result["issues"], source_bytes, f"{path}.issues", python=python)
    diagnostics(
        result["fallbacks"],
        source_bytes,
        f"{path}.fallbacks",
        python=python,
        fallback=True,
    )
    if result["complete"] != (not result["issues"]):
        fail(path, "complete disagrees with issues")
    if result["fallback_used"] != bool(result["fallbacks"]):
        fail(path, "fallback_used disagrees with fallbacks")


def validate_python_error(
    value: JsonObject, source_bytes: bytes, path: str, *, deadline: bool
) -> None:
    object_value(value, path, ("error", "message", "issues", "limit_kind"))
    string(value["message"], f"{path}.message")
    code = value["error"]
    label(code, PYTHON_ERRORS, path)
    if code == "limit_exceeded":
        label(value["limit_kind"], PYTHON_LIMITS, path)
    elif value["limit_kind"] is not None:
        fail(path, "unexpected limit kind")
    diagnostics(value["issues"], source_bytes, f"{path}.issues", python=True)
    if (code == "unresolved") != bool(value["issues"]):
        fail(path, "error issues disagree with code")
    if code == "cancelled" and not deadline:
        fail(path, "unexpected cancellation in deterministic measurement")


def validate_native_error(
    value: JsonObject, source_bytes: bytes, path: str, *, deadline: bool
) -> None:
    code = value.get("error")
    if code == "Unresolved":
        object_value(value, path, ("error", "issues"))
        diagnostics(value["issues"], source_bytes, f"{path}.issues")
        if not value["issues"]:
            fail(path, "empty unresolved error")
    elif code == "LimitExceeded":
        object_value(value, path, ("error", "limit"))
        label(value["limit"], NATIVE_LIMITS, path)
    else:
        object_value(value, path, ("error",))
        label(code, NATIVE_PLAIN_ERRORS, path)
        if code == "Cancelled" and not deadline:
            fail(path, "unexpected cancellation in deterministic measurement")


def validate_input(
    value: object, path: str, policy: str | None = None, *, python: bool = False
) -> str:
    fingerprint = object_value(value, path, ("text", "options"))
    text = string(fingerprint["text"], f"{path}.text", nonempty=False)
    fields = (
        ("ambiguity_policy", "hints", "cancellation", "deadline_ms")
        if python
        else ("ambiguity_policy", "hints")
    )
    options = object_value(fingerprint["options"], f"{path}.options", fields)
    actual_policy = options["ambiguity_policy"]
    label(actual_policy, POLICIES if python else NATIVE_POLICY_LABELS, path)
    if policy is not None and actual_policy.lower() != policy:
        fail(path, "policy and options disagree")
    if python and (
        options["cancellation"] is not None or options["deadline_ms"] is not None
    ):
        fail(path, "unexpected controlled options in frozen Python cohorts")
    hint_fields = ("start_byte", "end_byte", "kind") if python else ("range", "kind")
    bound_fields = ("start_byte", "end_byte") if python else ("start", "end")
    for item in array(options["hints"], f"{path}.hints"):
        hint = object_value(item, f"{path}.hint", hint_fields)
        label(hint["kind"], labels(HINT_KINDS, python=python), f"{path}.hint.kind")
        bounds = hint if python else object_value(hint["range"], path, ("start", "end"))
        for key in bound_fields:
            integer(bounds[key], f"{path}.hint.{key}")
    return text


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


def validate_snapshots(
    section: JsonObject,
    path: str,
    *,
    python: bool = False,
    expected: JsonObject | None = None,
    identity: str | None = None,
) -> None:
    inputs = object_value(section.get("inputs"), f"{path}.inputs")
    outcomes = object_value(section.get("snapshots"), f"{path}.snapshots")
    if not inputs or inputs.keys() != outcomes.keys():
        fail(path, "input/outcome snapshot coverage differs")
    if expected is not None and inputs != expected:
        fail(path, "prepared inputs/order/options differ from frozen fixtures")
    for key, fingerprint in inputs.items():
        text = validate_input(fingerprint, f"{path}.{key}", python=python)
        validate_outcome(
            outcomes[key], text, f"{path}.{key}", python=python, identity=identity
        )


def expected_cohorts(policies: Iterable[str], *, expanded: bool) -> set[str]:
    if expanded:
        return {f"{cohort}:{policy}" for cohort in COHORTS for policy in policies}
    return set(COHORTS)


def cohort_cases(
    cases: Sequence[JsonObject], cohort: str, *, expanded: bool
) -> Sequence[JsonObject]:
    return cases if expanded else [case for case in cases if case["cohort"] == cohort]


def prepared_hints(case: JsonObject, shift: int) -> list[JsonObject]:
    if "hint" not in case:
        return []
    hint = case["hint"]
    return [
        {
            "start_byte": hint["start"] + shift,
            "end_byte": hint["end"] + shift,
            "kind": hint["kind"],
        }
    ]


def native_options(policy: str, hints: Iterable[JsonObject]) -> JsonObject:
    return {
        "ambiguity_policy": policy.capitalize(),
        "hints": [
            {
                "range": {"start": hint["start_byte"], "end": hint["end_byte"]},
                "kind": hint["kind"].capitalize(),
            }
            for hint in hints
        ],
    }


def prepared_inputs(
    cases: Sequence[JsonObject],
    policies: Sequence[str],
    *,
    expanded: bool = False,
    python: bool = True,
) -> JsonObject:
    prepared: JsonObject = {}
    for cohort in COHORTS:
        selected = cohort_cases(cases, cohort, expanded=expanded)
        workloads = (
            ((case, policy) for policy in policies for case in selected)
            if expanded
            else ((case, policy) for case in selected for policy in policies)
        )
        for case, policy in workloads:
            prefix = PREFIX if expanded and cohort == "medium" else ""
            hints = prepared_hints(case, len(prefix.encode("utf-8")))
            options = (
                {
                    "ambiguity_policy": policy,
                    "hints": hints,
                    "cancellation": None,
                    "deadline_ms": None,
                }
                if python
                else native_options(policy, hints)
            )
            prepared[f"{cohort}:{case['id']}:{policy}"] = {
                "text": prefix + case["text"],
                "options": options,
            }
    return prepared


def fixture_cases(root: Path = ROOT) -> list[JsonObject]:
    return [case for name in CORPUS_FILES for case in load(root / "benches" / name)]


def python_counts(
    cases: Sequence[JsonObject], policies: Sequence[str], *, expanded: bool = False
) -> dict[str, int]:
    result: dict[str, int] = {}
    for cohort in COHORTS:
        selected = cohort_cases(cases, cohort, expanded=expanded)
        groups: Iterable[Sequence[str]] = (
            [(policy,) for policy in policies] if expanded else [policies]
        )
        for group in groups:
            keys = [
                f"{cohort}:{case['class']}:{policy}"
                for case in selected
                for policy in group
            ]
            if not keys:
                fail("python.coverage", "empty cohort")
            result.update(Counter(keys[i % len(keys)] for i in range(COHORT_SAMPLES)))
    return result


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
