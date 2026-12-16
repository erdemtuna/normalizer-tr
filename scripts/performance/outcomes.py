"""Validate source coordinates, snapshots, results and error records."""

import re

from scripts.common import JsonObject
from scripts.performance.schema import (
    POLICIES,
    UTF8_CONTINUATION_BITS,
    UTF8_CONTINUATION_MASK,
    array,
    boolean,
    fail,
    integer,
    label,
    object_value,
    string,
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
# Before 0.11.0 an expired deadline reported Cancelled; base runs still emit it.
NATIVE_DEADLINE_ERRORS = ("DeadlineExceeded", "Cancelled")
NATIVE_PLAIN_ERRORS = ("InvalidInput", "InvalidHint", *NATIVE_DEADLINE_ERRORS)
PYTHON_ERRORS = (
    "invalid_input",
    "invalid_hint",
    "unresolved",
    "limit_exceeded",
    "cancelled",
    "deadline_exceeded",
)
PYTHON_DEADLINE_ERRORS = ("deadline_exceeded", "cancelled")
PYTHON_LIMITS = ("input", "hints", "candidates", "result")


def labels(values: tuple[str, ...], *, python: bool) -> tuple[str, ...]:
    return PYTHON_LABELS[values] if python else values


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
    if code in PYTHON_DEADLINE_ERRORS and not deadline:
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
        if code in NATIVE_DEADLINE_ERRORS and not deadline:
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
