"""Frozen workload inventory and prepared benchmark inputs."""

from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path

from scripts.common import ROOT, JsonObject
from scripts.performance.schema import (
    COHORT_SAMPLES,
    COHORTS,
    INVENTORY_PATH,
    POLICIES,
    PYTHON_METHOD,
    VERSION,
    WorkloadKey,
    array,
    fail,
    integer,
    label,
    load,
    object_value,
    string,
)

PREFIX = (
    "Bu sentetik paragraf kaynak metnin ve miktarların birlikte okunmasını kontrol eder. "
    * 4
)

CORPUS_FILES = ("corpus.json", "intent-corpus.json")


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
