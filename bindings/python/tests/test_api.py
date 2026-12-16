import concurrent.futures
import dataclasses
import inspect
import sys
import threading
import time
from pathlib import Path
from typing import get_args

import normalizer_tr
import pytest
from normalizer_tr import CancellationToken, Hint, NormalizationError, Normalizer
from normalizer_tr._native import NativeNormalizer

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures"


def test_public_exports_call_defaults_and_record_fields() -> None:
    assert set(normalizer_tr.__all__) == {
        "Normalizer",
        "NormalizationError",
        "Hint",
        "HintKind",
        "Issue",
        "Segment",
        "NormalizeResult",
        "FallbackDiagnostic",
        "CancellationToken",
        "NORMALIZER_ID",
        "BUILD_VERSION",
        "SegmentKind",
        "IssueCategory",
        "FallbackClass",
        "FallbackReason",
        "FallbackStrategy",
        "ErrorCode",
        "LimitKind",
    }
    assert list(inspect.signature(Normalizer).parameters) == []
    parameters = inspect.signature(Normalizer.normalize).parameters
    assert list(parameters) == [
        "self",
        "text",
        "ambiguity_policy",
        "hints",
        "cancellation",
        "deadline_ms",
    ]
    assert parameters["ambiguity_policy"].default == "preserve"
    assert parameters["hints"].default == ()
    assert parameters["cancellation"].default is None
    assert parameters["deadline_ms"].default is None
    assert all(
        parameters[name].kind == inspect.Parameter.KEYWORD_ONLY
        for name in ("ambiguity_policy", "hints", "cancellation", "deadline_ms")
    )
    for name, expected in {
        "Hint": ("start_byte", "end_byte", "kind"),
        "Issue": ("start_byte", "end_byte", "category", "explanation"),
        "Segment": ("start_byte", "end_byte", "kind", "text", "rule_id"),
        "FallbackDiagnostic": (
            "start_byte",
            "end_byte",
            "attempted_class",
            "reason",
            "original_category",
            "strategy",
        ),
        "NormalizeResult": (
            "normalized_text",
            "locale",
            "normalizer_id",
            "complete",
            "segments",
            "issues",
            "fallbacks",
        ),
    }.items():
        cls = getattr(normalizer_tr, name)
        assert tuple(field.name for field in dataclasses.fields(cls)) == expected
        assert cls.__dataclass_params__.frozen
    assert dataclasses.fields(normalizer_tr.NormalizeResult)[-1].default == ()


@pytest.mark.parametrize(
    ("source", "policy", "expected", "complete"),
    [
        ("ö 25 TL", "preserve", "ö yirmi beş Türk lirası", True),
        ("ö 25 TL", "reject", "ö yirmi beş Türk lirası", True),
        ("ö AB12", "preserve", "ö AB12", False),
        ("ö AB12", "fallback", "ö a be bir iki", True),
    ],
)
def test_native_records_own_text_and_preserve_wire_shapes(
    source: str, policy: str, expected: str, *, complete: bool
) -> None:
    native = NativeNormalizer()
    record = native.normalize(source, policy, [])
    native.normalize("5 kg", "reject", [])
    del native

    assert isinstance(record, tuple)
    assert len(record) == 7
    text, locale, identity, is_complete, segments, issues, fallbacks = record
    assert text == expected
    assert locale == "tr-TR"
    assert identity == normalizer_tr.NORMALIZER_ID
    assert isinstance(is_complete, bool)
    assert is_complete == complete
    for collection in (segments, issues, fallbacks):
        assert isinstance(collection, list)
        assert all(isinstance(item, tuple) for item in collection)
    for segment in segments:
        assert len(segment) == 5
        assert all(isinstance(value, int) for value in segment[:2])
        assert all(isinstance(value, str) for value in segment[2:])
    for issue in issues:
        assert len(issue) == 4
        assert all(isinstance(value, int) for value in issue[:2])
        assert all(isinstance(value, str) for value in issue[2:])
    for fallback in fallbacks:
        assert len(fallback) == 6
        assert all(isinstance(value, int) for value in fallback[:2])
        assert all(isinstance(value, str) for value in fallback[2:4])
        assert fallback[4] is None or isinstance(fallback[4], str)
        assert isinstance(fallback[5], str)
    assert "".join(segment[3] for segment in segments) == text
    assert segments[0][:2] == (0, 3)
    assert segments[-1][1] == len(source.encode("utf-8"))
    if not complete:
        assert len(issues) == 1
        assert issues[0][:3] == (3, 7, "protected_identifier")
    else:
        assert issues == []
    if policy == "fallback":
        assert fallbacks == [
            (
                3,
                7,
                "identifier",
                "protected_identifier",
                "protected_identifier",
                "literal",
            )
        ]
    else:
        assert fallbacks == []


def test_golden_and_exact_original_ranges() -> None:
    text = (FIXTURES / "financial-input.txt").read_text(encoding="utf-8").rstrip("\r\n")
    expected = (
        (FIXTURES / "financial-output.txt").read_text(encoding="utf-8").rstrip("\r\n")
    )
    for policy in ("preserve", "reject"):
        result = Normalizer().normalize(text, ambiguity_policy=policy)
        assert result.normalized_text == expected
        assert result.complete
        assert result.issues == ()
        assert result.locale == "tr-TR"
        assert [
            (s.kind, s.start_byte, s.end_byte)
            for s in result.segments
            if s.kind != "verbatim"
        ] == [
            ("date", 0, 13),
            ("time", 19, 27),
            ("percent", 51, 60),
            ("abbreviation", 70, 73),
            ("money", 80, 95),
        ]
        assert "".join(s.text for s in result.segments) == expected
        with pytest.raises(dataclasses.FrozenInstanceError):
            result.complete = False  # type: ignore[misc]  # asserts the runtime freeze
        with pytest.raises(dataclasses.FrozenInstanceError):
            result.segments[0].text = "changed"  # type: ignore[misc]  # asserts the runtime freeze
    assert "torch" not in sys.modules
    assert "huggingface_hub" not in sys.modules


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_crlf_and_decomposed_hints_keep_original_coordinates(policy: str) -> None:
    normalizer = Normalizer()
    source = "o\u0308\r\n1;\r\n2;\t3"
    result = normalizer.normalize(
        source,
        ambiguity_policy=policy,
        hints=(
            Hint(12, 13, "cardinal"),
            Hint(5, 6, "cardinal"),
            Hint(9, 10, "cardinal"),
        ),
    )
    assert result.normalized_text == "o\u0308\r\nbir;\r\niki;\tüç"
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    assert [
        (s.start_byte, s.end_byte, s.kind, s.rule_id)
        for s in result.segments
        if s.kind != "verbatim"
    ] == [
        (5, 6, "cardinal", "number"),
        (9, 10, "cardinal", "number"),
        (12, 13, "cardinal", "number"),
    ]
    encoded = source.encode("utf-8")
    boundaries = set(range(len(encoded) + 1)) - {1, 2, 4, 8}
    cursor = 0
    for segment in result.segments:
        assert segment.start_byte == cursor
        assert segment.start_byte < segment.end_byte
        assert segment.start_byte in boundaries
        assert segment.end_byte in boundaries
        if segment.kind == "verbatim":
            original = encoded[segment.start_byte : segment.end_byte].decode()
            assert segment.text == original
        cursor = segment.end_byte
    assert cursor == len(encoded)
    assert "".join(s.text for s in result.segments) == result.normalized_text


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize(
    ("source", "start", "end"),
    [
        ("1\r\n2", 0, 2),
        ("1\r\n2", 2, 4),
        ("1\r\n2", 0, 5),
        ("1\r\n2", 0, (1 << 63) - 1),
        ("1\r\n2", 3, 3),
        ("1\r\n2", 4, 3),
        ("o\u0308\r\n2", 0, 1),
        ("25 TL\r\n2", 0, 2),
        ("AB12\r\n2", 2, 4),
    ],
)
def test_invalid_original_hints_remain_errors_in_all_policies(
    policy: str, source: str, start: int, end: int
) -> None:
    with pytest.raises(NormalizationError) as error:
        Normalizer().normalize(
            source, ambiguity_policy=policy, hints=(Hint(start, end, "cardinal"),)
        )
    assert error.value.code == "invalid_hint"
    assert error.value.issues == ()
    assert error.value.limit_kind is None
    assert not hasattr(error.value, "normalized_text")


def test_partial_strict_and_unicode() -> None:
    normalizer = Normalizer()
    partial = normalizer.normalize("25 TL; 1.234")
    assert not partial.complete
    assert partial.normalized_text == "yirmi beş Türk lirası; 1.234"
    with pytest.raises(NormalizationError) as error:
        normalizer.normalize("25 TL; 1.234", ambiguity_policy="reject")
    assert error.value.code == "unresolved"
    assert error.value.issues == partial.issues
    assert not hasattr(error.value, "normalized_text")
    with pytest.raises(AttributeError):
        error.value.issues = ()  # type: ignore[misc]  # asserts the read-only property
    text = "ü 4’u\u0308n"
    result = normalizer.normalize(text)
    assert result.normalized_text == "ü dördün"
    assert result.segments[-1].end_byte == len(text.encode("utf-8"))
    assert normalizer.normalize("TBMM’ye").normalized_text == "te be me meye"
    assert (
        normalizer.normalize("ö 00042", hints=[Hint(3, 8, "digits")]).normalized_text
        == "ö sıfır sıfır sıfır dört iki"
    )


@pytest.mark.parametrize("value", [True, False, -1, 1.5, "2", 1 << 80])
def test_hint_integer_types(value: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        Hint(value, 3, "digits")  # type: ignore[arg-type]  # exercises runtime validation


@pytest.mark.parametrize("kind", ["Digits", "", None, 1, ["digits"], {"digits": 1}])
def test_hint_kind_rejects_unknown_values(kind: object) -> None:
    with pytest.raises(ValueError, match="unsupported hint kind"):
        Hint(0, 1, kind)  # type: ignore[arg-type]  # exercises runtime validation


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("kind", get_args(normalizer_tr.HintKind))
def test_public_hint_kinds_have_native_mappings(
    policy: str, kind: normalizer_tr.HintKind
) -> None:
    # Empty spans fail in Rust after the binding maps the kind.
    with pytest.raises(NormalizationError) as error:
        Normalizer().normalize("1", ambiguity_policy=policy, hints=(Hint(0, 0, kind),))
    assert error.value.code == "invalid_hint"
    assert error.value.issues == ()
    assert error.value.limit_kind is None


@pytest.mark.parametrize("deadline", [True, False, 0, -1, 60001, 1.5, "1", 1 << 80])
def test_deadline_types(deadline: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        Normalizer().normalize("1", deadline_ms=deadline)  # type: ignore[arg-type]  # exercises runtime validation


def test_real_errors_and_control() -> None:
    n = Normalizer()
    for text, code in [
        ("", "invalid_input"),
        ("\ud800", "invalid_input"),
        ("a\u202e12", "invalid_input"),
        ("a" * 32769, "limit_exceeded"),
    ]:
        with pytest.raises(NormalizationError) as error:
            n.normalize(text)
        assert error.value.code == code
        if code == "limit_exceeded":
            assert error.value.limit_kind == "input"
    with pytest.raises(TypeError):
        Normalizer("latest")  # type: ignore[call-arg]  # the constructor takes no version
    with pytest.raises(NormalizationError) as error:
        n.normalize("ü12", hints=[Hint(1, 4, "cardinal")])
    assert error.value.code == "invalid_hint"
    token = CancellationToken()
    token.cancel()
    with pytest.raises(NormalizationError) as error:
        n.normalize("1", cancellation=token, deadline_ms=60000)
    assert error.value.code == "cancelled"
    for value in (1, b"1", None):
        with pytest.raises(TypeError):
            n.normalize(value)  # type: ignore[arg-type]  # exercises runtime validation


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_cancellation_token_reuse_preserves_results_and_shared_state(
    policy: str,
) -> None:
    normalizer = Normalizer()
    token = CancellationToken()
    assert token.is_cancelled() is False
    expected = normalizer.normalize("ö 25 TL", ambiguity_policy=policy)
    assert expected.normalized_text == "ö yirmi beş Türk lirası"
    assert expected.complete
    assert not expected.issues
    assert not expected.fallbacks
    for _ in range(2):
        assert (
            normalizer.normalize("ö 25 TL", ambiguity_policy=policy, cancellation=token)
            == expected
        )
        assert token.is_cancelled() is False
    token.cancel()
    assert token.is_cancelled() is True
    token.cancel()
    assert token.is_cancelled() is True
    with pytest.raises(NormalizationError) as error:
        normalizer.normalize("ö 25 TL", ambiguity_policy=policy, cancellation=token)
    assert error.value.code == "cancelled"
    assert error.value.issues == ()
    assert error.value.limit_kind is None


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_deadline_is_a_real_monotonic_core_error(policy: str) -> None:
    n = Normalizer()
    token = CancellationToken()
    errors: list[str] = []
    for _ in range(5):
        try:
            n.normalize(
                "a" + "\u0315\u0300" * 8000,
                ambiguity_policy=policy,
                cancellation=token,
                deadline_ms=1,
            )
        except NormalizationError as error:
            errors.append(error.code)
        assert token.is_cancelled() is False
    assert set(errors) == {"deadline_exceeded"}
    assert n.normalize(
        "ö 25 TL", ambiguity_policy=policy, cancellation=token
    ) == n.normalize("ö 25 TL", ambiguity_policy=policy)
    token.cancel()
    with pytest.raises(NormalizationError) as cancelled:
        n.normalize(
            "a" + "\u0315\u0300" * 8000,
            ambiguity_policy=policy,
            cancellation=token,
            deadline_ms=1,
        )
    # Precedence over an expired deadline is owned and tested by the core.
    assert cancelled.value.code == "cancelled", (
        "explicit cancellation maps to cancelled"
    )


def test_actual_concurrent_calls_and_other_thread_cancellation() -> None:
    n = Normalizer()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: n.normalize("25 TL"), range(100)))
    assert all(result.normalized_text == "yirmi beş Türk lirası" for result in results)
    token = CancellationToken()
    assert token.is_cancelled() is False
    worker_count = 2
    began = threading.Barrier(worker_count + 1)

    def work() -> str:
        began.wait(timeout=5)
        for _ in range(10000):
            try:
                n.normalize("123 " * 3000, cancellation=token)
            except NormalizationError as exc:
                return exc.code
        return "not_cancelled"

    with concurrent.futures.ThreadPoolExecutor() as pool:
        tasks = [pool.submit(work) for _ in range(worker_count)]
        began.wait(timeout=5)
        time.sleep(0.002)
        pool.submit(token.cancel).result(timeout=5)
        assert token.is_cancelled() is True
        assert all(task.result(timeout=5) == "cancelled" for task in tasks)
