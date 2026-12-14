"""Dev-only installed-wheel latency sampler; no model imports or network."""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import hashlib
import importlib
import json
import platform
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Protocol, TypeAlias, TypedDict

from scripts.common import (
    ROOT,
    JsonObject,
    check_source_revisions,
    source_revisions,
    write,
)
from scripts.performance_report import (
    VERSION,
    admit_python,
    inventory,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from types import ModuleType
    from typing import Unpack

    from normalizer_tr import (
        Hint,
        Issue,
        NormalizationError,
        Normalizer,
        NormalizeResult,
    )

    ErrorOutcome: TypeAlias = tuple[str, tuple[Issue, ...], str | None]
    Outcome: TypeAlias = NormalizeResult | ErrorOutcome

COHORTS = ("short", "medium")
CORPUS_POLICIES = ("preserve", "reject")
CONTRACT_POLICIES = ("preserve", "reject", "fallback")
WARMUP_CALLS = 2000
TIMED_CALLS = 10_000
CONSTRUCTOR_SAMPLES = 100
CONCURRENT_CALLS = 1000
CONCURRENT_WORKERS = 8
CLOCK_SAMPLES = 10_000
PERCENT = 100
SHORT_INPUT_MAX_BYTES = 256
MEDIUM_INPUT_MIN_BYTES = 257
MEDIUM_INPUT_MAX_BYTES = 1024
MEDIUM_CONTRACT_PREFIX = (
    "Bu sentetik paragraf kaynak metnin ve miktarların birlikte okunmasını kontrol eder. "
    * 4
)


class Options(TypedDict, total=False):
    ambiguity_policy: str
    hints: tuple[Hint, ...]


class SupportsNormalize(Protocol):
    def normalize(
        self, text: str, /, **options: Unpack[Options]
    ) -> NormalizeResult: ...


@dataclasses.dataclass(frozen=True, slots=True)
class Binding:
    """Installed facade, resolved at run time so this module imports without a wheel."""

    module: ModuleType
    normalizer: type[Normalizer]
    hint: type[Hint]
    error: type[NormalizationError]

    def invoke(self, n: SupportsNormalize, text: str, options: Options) -> Outcome:
        try:
            return n.normalize(text, **options)
        except self.error as error:
            return (error.code, error.issues, error.limit_kind)

    def snapshot(self, n: SupportsNormalize, text: str, options: Options) -> JsonObject:
        try:
            result = n.normalize(text, **options)
        except self.error as error:
            return {
                "error": error.code,
                "message": str(error),
                "issues": [dataclasses.asdict(issue) for issue in error.issues],
                "limit_kind": error.limit_kind,
            }
        value = dataclasses.asdict(result)
        for field in ("segments", "issues", "fallbacks"):
            value[field] = list(value[field])
        return {"result": {**value, "fallback_used": result.fallback_used}}


def binding() -> Binding:
    module = importlib.import_module("normalizer_tr")
    return Binding(module, module.Normalizer, module.Hint, module.NormalizationError)


def fingerprint(text: str, options: Options) -> JsonObject:
    return {
        "text": text,
        "options": {
            "ambiguity_policy": options["ambiguity_policy"],
            "hints": [dataclasses.asdict(hint) for hint in options.get("hints", ())],
            "cancellation": None,
            "deadline_ms": None,
        },
    }


def quantiles(values: Sequence[int]) -> JsonObject:
    ordered = sorted(values)

    def at(percent: int) -> int:
        return ordered[max(0, (len(ordered) * percent + PERCENT - 1) // PERCENT - 1)]

    return {
        "count": len(ordered),
        "p50_ns": at(50),
        "p95_ns": at(95),
        "p99_ns": at(99),
        "max_ns": ordered[-1],
    }


@dataclasses.dataclass(frozen=True, slots=True)
class Request:
    cohort: str
    case: JsonObject
    text: str
    options: Options
    policy: str

    @property
    def key(self) -> str:
        return f"{self.cohort}:{self.case['id']}:{self.policy}"

    @property
    def class_key(self) -> str:
        return f"{self.cohort}:{self.case['class']}:{self.policy}"


class PreparedCall(NamedTuple):
    request: Request
    expected: Outcome


@dataclasses.dataclass
class Sampler:
    """Records reviewed goldens and per-class timings for one public normalizer."""

    api: Binding
    normalizer: SupportsNormalize
    inputs: dict[str, JsonObject] = dataclasses.field(default_factory=dict)
    snapshots: dict[str, JsonObject] = dataclasses.field(default_factory=dict)
    order: list[str] = dataclasses.field(default_factory=list)
    per_class: dict[str, list[int]] = dataclasses.field(default_factory=dict)

    def options(self, case: JsonObject, policy: str, shift: int = 0) -> Options:
        options: Options = {"ambiguity_policy": policy}
        if "hint" in case:
            hint = case["hint"]
            options["hints"] = (
                self.api.hint(hint["start"] + shift, hint["end"] + shift, hint["kind"]),
            )
        return options

    def prepare(self, request: Request) -> PreparedCall:
        n, text, options = self.normalizer, request.text, request.options
        expected = self.api.invoke(n, text, options)
        self.inputs[request.key] = fingerprint(text, options)
        self.snapshots[request.key] = self.api.snapshot(n, text, options)
        self.order.append(request.key)
        return PreparedCall(request, expected)

    def warm_up(self, prepared: Sequence[PreparedCall]) -> None:
        invoke, n = self.api.invoke, self.normalizer
        for index in range(WARMUP_CALLS):
            request = prepared[index % len(prepared)].request
            invoke(n, request.text, request.options)

    def timed(
        self, prepared: Sequence[PreparedCall], *, check_first_pass: bool = False
    ) -> list[int]:
        invoke, n = self.api.invoke, self.normalizer
        times = []
        for index in range(TIMED_CALLS):
            request, expected = prepared[index % len(prepared)]
            text, options = request.text, request.options
            if check_first_pass and index < len(prepared):
                assert invoke(n, text, options) == expected
            start = time.perf_counter_ns()
            result = invoke(n, text, options)
            del result
            elapsed = time.perf_counter_ns() - start
            times.append(elapsed)
            self.per_class.setdefault(request.class_key, []).append(elapsed)
        return times

    def concurrent(self, prepared: Sequence[PreparedCall]) -> list[int]:
        invoke, n = self.api.invoke, self.normalizer

        def worker(index: int) -> int:
            request, expected = prepared[index % len(prepared)]
            start = time.perf_counter_ns()
            result = invoke(n, request.text, request.options)
            elapsed = time.perf_counter_ns() - start
            assert result == expected
            return elapsed

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=CONCURRENT_WORKERS
        ) as pool:
            return list(pool.map(worker, range(CONCURRENT_CALLS)))

    def assert_reproducible(self, prepared: Sequence[PreparedCall]) -> None:
        n = self.normalizer
        for request, expected in prepared:
            assert self.api.invoke(n, request.text, request.options) == expected
            snapshot = self.api.snapshot(n, request.text, request.options)
            assert snapshot == self.snapshots[request.key]

    def assert_snapshots(self, prepared: Sequence[PreparedCall]) -> None:
        n = self.normalizer
        for request, _ in prepared:
            snapshot = self.api.snapshot(n, request.text, request.options)
            assert snapshot == self.snapshots[request.key]

    def goldens(self) -> JsonObject:
        return {"inputs": self.inputs, "snapshots": self.snapshots, "order": self.order}

    def per_class_quantiles(self) -> JsonObject:
        return {key: quantiles(values) for key, values in self.per_class.items()}


def constructor_samples(factory: type[Normalizer]) -> list[int]:
    samples = []
    for _ in range(CONSTRUCTOR_SAMPLES):
        begin = time.perf_counter_ns()
        instance = factory()
        del instance
        samples.append(time.perf_counter_ns() - begin)
    return samples


def measure(
    corpus: Sequence[JsonObject], policies: Sequence[str] = CORPUS_POLICIES
) -> JsonObject:
    api = binding()
    factory = api.normalizer
    begin = time.perf_counter_ns()
    n = factory()
    first = time.perf_counter_ns() - begin
    constructors = constructor_samples(factory)
    sampler = Sampler(api, n)
    cohorts = {}
    concurrent_timings = {}
    for cohort in COHORTS:
        prepared = [
            sampler.prepare(
                Request(
                    cohort, case, case["text"], sampler.options(case, policy), policy
                )
            )
            for case in corpus
            if case["cohort"] == cohort
            for policy in policies
        ]
        sampler.warm_up(prepared)
        times = sampler.timed(prepared, check_first_pass=True)
        sampler.assert_reproducible(prepared)
        cohorts[cohort] = quantiles(times)
        concurrent_timings[cohort] = quantiles(sampler.concurrent(prepared))
        sampler.assert_snapshots(prepared)
    return {
        **sampler.goldens(),
        "normalizer_id": n.normalizer_id,
        "constructor_first_ns": first,
        "subsequent_same_process_constructor": quantiles(constructors),
        "cohorts": cohorts,
        "per_class_policy": sampler.per_class_quantiles(),
        "concurrent": concurrent_timings,
    }


def assert_cohort_size(text: str, cohort: str) -> None:
    size = len(text.encode("utf-8"))
    if cohort == "short":
        assert size <= SHORT_INPUT_MAX_BYTES
    else:
        assert MEDIUM_INPUT_MIN_BYTES <= size <= MEDIUM_INPUT_MAX_BYTES


def assert_contract_outcome(call: PreparedCall, prefix: str) -> None:
    case, policy, expected = call.request.case, call.request.policy, call.expected
    unresolved = "category" in case
    if unresolved and policy == "reject":
        assert isinstance(expected, tuple)
        assert expected[0] == "unresolved"
        return
    assert not isinstance(expected, tuple)
    written = (
        case["fallback"]
        if unresolved and policy == "fallback"
        else case["text"]
        if unresolved
        else case["expected"]
    )
    assert expected.normalized_text == prefix + written
    assert expected.complete == (not unresolved or policy == "fallback")
    assert expected.fallback_used == (unresolved and policy == "fallback")


def policy_contract_measurement() -> JsonObject:
    api = binding()
    path = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "fixtures"
        / "policy-contract.json"
    )
    files = [
        path,
        *(path.parent / name for name in json.loads(path.read_text(encoding="utf-8"))),
    ]
    cases = [
        case
        for file in files[1:]
        for case in json.loads(file.read_text(encoding="utf-8"))
    ]
    sampler = Sampler(api, api.normalizer())
    cohorts = {}
    for cohort in COHORTS:
        prefix = MEDIUM_CONTRACT_PREFIX if cohort == "medium" else ""
        shift = len(prefix.encode("utf-8"))
        for policy in CONTRACT_POLICIES:
            prepared = []
            for case in cases:
                text = prefix + case["text"]
                assert_cohort_size(text, cohort)
                options = sampler.options(case, policy, shift)
                call = sampler.prepare(Request(cohort, case, text, options, policy))
                assert_contract_outcome(call, prefix)
                prepared.append(call)
            sampler.warm_up(prepared)
            samples = sampler.timed(prepared)
            sampler.assert_reproducible(prepared)
            cohorts[f"{cohort}:{policy}"] = quantiles(samples)
    return {
        **sampler.goldens(),
        "input_sha256": hashlib.sha256(
            b"".join(file.read_bytes() for file in files)
        ).hexdigest(),
        "input_cases": cases,
        "method": "separate policy cohorts; reviewed goldens; 2000 warmups and 10000 installed public calls including disposal; no filtering",
        "cohorts": cohorts,
        "per_class_policy": sampler.per_class_quantiles(),
    }


def module_file(module: ModuleType) -> str:
    if module.__file__ is None:
        raise RuntimeError(f"{module.__name__} has no file location")
    return module.__file__


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    revisions = source_revisions(ROOT)
    module = binding().module
    native = importlib.import_module("normalizer_tr._native")
    native_path = Path(module_file(native)).resolve()
    native_hash = hashlib.sha256(native_path.read_bytes()).hexdigest()
    import_path = module_file(module)
    if "site-packages" not in import_path:
        raise RuntimeError(
            "sampler requires the installed wheel, not the source facade"
        )
    catalog, _ = inventory()
    files = [
        Path(__file__).with_name(name) for name in ("corpus.json", "intent-corpus.json")
    ]
    corpus = [
        case for file in files for case in json.loads(file.read_text(encoding="utf-8"))
    ]
    clock = []
    for _ in range(CLOCK_SAMPLES):
        start = time.perf_counter_ns()
        clock.append(time.perf_counter_ns() - start)
    report: JsonObject = {
        "schema_version": VERSION,
        "report_kind": "installed-python",
        "method_id": catalog["python_method"],
        "workload_inventory": catalog,
        "methods": catalog["python"],
        "identity": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": str(Path(sys.executable).resolve()),
            "native_path": str(native_path),
            "native_sha256": native_hash,
            "import_path": str(Path(import_path).resolve()),
            "build_version": module.BUILD_VERSION,
            "normalizer_id": module.NORMALIZER_ID,
            "source_sha": revisions[ROOT],
            "tooling_sha": revisions[ROOT],
        },
        "corpus_sha256": {
            file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in files
        },
        "clock_overhead": quantiles(clock),
        "measurement": measure(corpus),
        "fallback_measurement": measure(corpus, ("fallback",)),
        "expanded_coverage_measurement": policy_contract_measurement(),
        "allocation_instrumentation": "unavailable for Rust native allocations; no inferred counts or peak-memory claim",
    }
    report["policy_contract_sha256"] = report["expanded_coverage_measurement"][
        "input_sha256"
    ]
    check_source_revisions(revisions)
    if hashlib.sha256(native_path.read_bytes()).hexdigest() != native_hash:
        raise RuntimeError("loaded native file changed during sampling")
    admit_python(report)
    write(args.output, report)


if __name__ == "__main__":
    main()
