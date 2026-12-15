"""Frozen report schema, strict JSON primitives and timing validation."""

import hashlib
import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from scripts.common import JsonObject

# Reports are parsed JSON whose shape is checked at runtime by the validators.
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
