"""Installed telephone-owner policy, source-boundary and hint regressions."""

import dataclasses
import json
from pathlib import Path
from typing import TypedDict

import pytest
from normalizer_tr import (
    FallbackDiagnostic,
    Hint,
    HintKind,
    Issue,
    NormalizationError,
    Normalizer,
)


class PhoneCase(TypedDict):
    id: str
    text: str
    fallback: str
    strategy: str


PHONE = "0532 123 45 67'den"
PHONE_CASES: list[PhoneCase] = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "tests"
        / "fixtures"
        / "policy-contract"
        / "telephone-ownership.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_sentence_period_is_outside_telephone_and_code_hint_ranges(policy: str) -> None:
    prefix = "O\u0308nce "
    phone = "0532 123 45 67"
    start = len(prefix.encode("utf-8"))
    end = start + len(phone)
    source = f"{prefix}{phone}. Sonra 0042."
    code_end = len(source.encode("utf-8")) - 1
    hints = [Hint(start, end, "telephone"), Hint(code_end - 4, code_end, "digits")]
    normalizer = Normalizer()
    result = normalizer.normalize(source, ambiguity_policy=policy, hints=hints)
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    assert result.normalized_text == (
        f"{prefix}sıfır beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi."
        " Sonra sıfır sıfır dört iki."
    )
    assert [
        (segment.start_byte, segment.end_byte, segment.kind)
        for segment in result.segments
        if segment.kind != "verbatim"
    ] == [(start, end, "telephone"), (code_end - 4, code_end, "digits")]
    with pytest.raises(NormalizationError) as error:
        normalizer.normalize(
            source,
            ambiguity_policy=policy,
            hints=[Hint(start, end + 1, "telephone"), hints[1]],
        )
    assert error.value.code == "invalid_hint"


@pytest.mark.parametrize(
    ("phone", "literal", "strategy"),
    [
        (case["text"], case["fallback"], case["strategy"])
        for case in PHONE_CASES
        if case["id"]
        in (
            "phone-suffixed-national-owner",
            "phone-suffixed-mixed-hyphen",
            "phone-suffixed-adjoining-parentheses",
            "phone-suffixed-parenthesized-final-group",
            "phone-suffixed-parenthesized-tail",
            "phone-suffixed-noncomposing-mark",
            "phone-suffixed-marked-closer-before-tail",
            "phone-suffixed-marked-closer-after-tail",
            "phone-suffixed-empty-parenthesis-chain",
        )
    ],
)
@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("prefix", ["", "O\u0308nce ", "ö\r\n", "tel "])
def test_failed_phone_has_one_original_owner_and_independent_unit(
    policy: str, prefix: str, phone: str, literal: str, strategy: str
) -> None:
    source = f"{prefix}{phone}; 5 kg"
    start = len(prefix.encode("utf-8"))
    end = start + len(phone.encode("utf-8"))
    normalizer = Normalizer()
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        error = raised.value
        assert error.code == "unresolved"
        assert error.limit_kind is None
        assert error.issues == normalizer.normalize(source).issues
        assert not hasattr(error, "normalized_text")
        return
    result = normalizer.normalize(source, ambiguity_policy=policy)
    expected_phone = literal if policy == "fallback" else phone
    assert result.normalized_text == f"{prefix}{expected_phone}; beş kilogram"
    assert result.complete == (policy == "fallback")
    assert result.fallback_used == (policy == "fallback")
    expected: list[tuple[int, int, str, str, str]] = []
    if prefix:
        expected.append((0, start, "verbatim", prefix, "source.verbatim"))
    expected.extend(
        [
            (
                start,
                end,
                "fallback" if policy == "fallback" else "unresolved",
                expected_phone,
                "source.fallback" if policy == "fallback" else "source.unresolved",
            ),
            (end, end + 2, "verbatim", "; ", "source.verbatim"),
            (end + 2, end + 6, "unit", "beş kilogram", "quantity"),
        ]
    )
    assert [dataclasses.astuple(segment) for segment in result.segments] == expected
    if policy == "fallback":
        assert result.issues == ()
        assert [dataclasses.astuple(record) for record in result.fallbacks] == [
            (
                start,
                end,
                "identifier",
                "invalid_form",
                "invalid_expression",
                "unicode_code_point" if strategy == "UnicodeCodePoint" else "literal",
            )
        ]
    else:
        assert result.fallbacks == ()
        assert [dataclasses.astuple(issue) for issue in result.issues] == [
            (
                start,
                end,
                "invalid_expression",
                "expression has an invalid value, grammar, or suffix",
            )
        ]
    assert (
        "".join(segment.text for segment in result.segments) == result.normalized_text
    )


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("prefix", ["", "O\u0308nce "])
@pytest.mark.parametrize(
    ("start", "end", "kind"),
    [
        (0, 11, "digits"),
        (12, 18, "cardinal"),
        (0, 18, "telephone"),
        (0, 18, "digits"),
    ],
)
def test_failed_phone_cannot_be_cut_or_legalized_by_a_hint(
    policy: str, prefix: str, start: int, end: int, kind: HintKind
) -> None:
    offset = len(prefix.encode("utf-8"))
    with pytest.raises(NormalizationError) as raised:
        Normalizer().normalize(
            prefix + PHONE,
            ambiguity_policy=policy,
            hints=(Hint(offset + start, offset + end, kind),),
        )
    assert raised.value.code == "invalid_hint"
    assert raised.value.issues == ()
    assert raised.value.limit_kind is None


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize(
    ("phone", "end"),
    [
        ("0532 123 45-67'den", 8),
        ("0532 123 45(67)'den", 14),
        ("0532 123 45 (67'den)", 19),
        ("0532 123 45 67'd\u0308en", 11),
        ("0532 123 45(67)\u0301'den", 14),
    ],
)
def test_phone_punctuation_and_marks_do_not_allow_shortened_hints(
    policy: str, phone: str, end: int
) -> None:
    prefix = "O\u0308nce "
    start = len(prefix.encode("utf-8"))
    with pytest.raises(NormalizationError) as raised:
        Normalizer().normalize(
            prefix + phone,
            ambiguity_policy=policy,
            hints=(Hint(start, start + end, "digits"),),
        )
    assert raised.value.code == "invalid_hint"
    assert raised.value.issues == ()
    assert raised.value.limit_kind is None


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_valid_phone_keeps_following_suffixed_cardinal_and_whole_hint(
    policy: str,
) -> None:
    source = "0532 123 45 67 5'ten"
    result = Normalizer().normalize(
        source, ambiguity_policy=policy, hints=(Hint(0, 14, "telephone"),)
    )
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    assert [dataclasses.astuple(segment) for segment in result.segments] == [
        (
            0,
            14,
            "telephone",
            "sıfır beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi",
            "telephone.tr",
        ),
        (14, 15, "verbatim", " ", "source.verbatim"),
        (15, 20, "cardinal", "beşten", "number"),
    ]


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_parenthesis_suffix_does_not_pair_with_a_later_telephone_apostrophe(
    policy: str,
) -> None:
    first = "0532 123 45(67)'den"
    second = "0532 123 45 67'"
    source = first + " ; " + second
    expected_ranges = [(0, len(first)), (len(first) + 3, len(source))]
    records: tuple[Issue | FallbackDiagnostic, ...]
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            Normalizer().normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        records = raised.value.issues
    else:
        result = Normalizer().normalize(source, ambiguity_policy=policy)
        records = result.fallbacks if policy == "fallback" else result.issues
        assert result.complete == (policy == "fallback")
        if policy == "preserve":
            assert result.normalized_text == source
        else:
            assert result.normalized_text == (
                "sıfır beş üç iki bir iki üç dört beş aç parantez altı yedi "
                "kapat parantez kesme de e ne ; sıfır beş üç iki bir iki üç "
                "dört beş altı yedi kesme"
            )
    assert [
        (record.start_byte, record.end_byte) for record in records
    ] == expected_ranges


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize(
    ("neighbor", "kind", "spoken"),
    [
        ("AB12", "unresolved", "AB12"),
        ("5kg", "unit", "beş kilogram"),
        ("Claude", "pronunciation", "klod"),
        ("12", "cardinal", "on iki"),
    ],
)
def test_marked_phone_closer_keeps_the_following_owner(
    policy: str, neighbor: str, kind: str, spoken: str
) -> None:
    prefix = "O\u0308nce "
    phone = "0532 123 45 (67'den)\u0301"
    source = prefix + phone + neighbor + "; 5 kg"
    start = len(prefix.encode("utf-8"))
    end = start + len(phone.encode("utf-8"))
    tail_end = end + len(neighbor)
    normalizer = Normalizer()
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        assert raised.value.issues == normalizer.normalize(source).issues
        return
    result = normalizer.normalize(source, ambiguity_policy=policy)
    assert result.complete == (policy == "fallback")
    records = result.fallbacks if policy == "fallback" else result.issues
    assert (records[0].start_byte, records[0].end_byte) == (start, end)
    assert len(records) == (2 if neighbor == "AB12" else 1)
    if neighbor == "AB12":
        assert (records[1].start_byte, records[1].end_byte) == (end, tail_end)
        if policy == "fallback":
            tail = records[1]
            assert isinstance(tail, FallbackDiagnostic)
            assert tail.attempted_class == "identifier"
            assert tail.reason == "protected_identifier"
    else:
        assert any(
            (s.start_byte, s.end_byte, s.kind, s.text) == (end, tail_end, kind, spoken)
            for s in result.segments
        )
    cursor = 0
    for segment in result.segments:
        assert segment.start_byte == cursor
        cursor = segment.end_byte
    assert cursor == len(source.encode("utf-8"))
    assert "".join(s.text for s in result.segments) == result.normalized_text
    assert result.segments[-1].kind == "unit"
    assert result.segments[-1].text == "beş kilogram"


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("tail", ["'de", "'d2", "'den'de", "'"])
def test_repeated_tail_after_phone_closer_cannot_hide_the_next_empty_tail(
    policy: str, tail: str
) -> None:
    prefix = "O\u0308nce "
    first = "0532 123 45 (67'den)" + tail
    second = "0532 123 45 67'"
    source = prefix + first + " ; " + second + "; 5 kg"
    first_start = len(prefix.encode("utf-8"))
    first_end = first_start + len(first)
    second_start = first_end + 3
    second_end = second_start + len(second)
    normalizer = Normalizer()
    records: tuple[Issue | FallbackDiagnostic, ...]
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        records = raised.value.issues
    else:
        result = normalizer.normalize(source, ambiguity_policy=policy)
        assert result.complete == (policy == "fallback")
        records = result.fallbacks if policy == "fallback" else result.issues
        assert all(segment.kind != "telephone" for segment in result.segments)
        if policy == "preserve":
            assert (
                result.normalized_text
                == prefix + first + " ; " + second + "; beş kilogram"
            )
        assert "".join(s.text for s in result.segments) == result.normalized_text
    assert [(record.start_byte, record.end_byte) for record in records] == [
        (first_start, first_end),
        (second_start, second_end),
    ]
    with pytest.raises(NormalizationError) as raised:
        normalizer.normalize(
            source,
            ambiguity_policy=policy,
            hints=(Hint(second_start, second_end - 1, "telephone"),),
        )
    assert raised.value.code == "invalid_hint"


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize(
    ("prefix", "closing"),
    [("(", ")"), ("((", "))"), ("O\u0308nce (", ")"), ("‘", "’"), ('"', '"')],
)
def test_empty_tail_phone_compound_keeps_its_confirmed_outer_wrapper(
    policy: str, prefix: str, closing: str
) -> None:
    phone = "0532 123 45(67')'"
    source = prefix + phone + closing + "; 5 kg"
    start = len(prefix.encode("utf-8"))
    end = start + len(phone)
    normalizer = Normalizer()
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        assert [(i.start_byte, i.end_byte) for i in raised.value.issues] == [
            (start, end)
        ]
        return
    result = normalizer.normalize(source, ambiguity_policy=policy)
    records = result.fallbacks if policy == "fallback" else result.issues
    assert len(records) == 1
    assert (records[0].start_byte, records[0].end_byte) == (
        start,
        end,
    )
    expected_phone = (
        "sıfır beş üç iki bir iki üç dört beş aç parantez altı yedi kesme kapat parantez kesme"
        if policy == "fallback"
        else phone
    )
    assert (
        result.normalized_text == prefix + expected_phone + closing + "; beş kilogram"
    )
    assert result.complete == (policy == "fallback")
    assert "".join(s.text for s in result.segments) == result.normalized_text


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("prefix", ["'‘(’' ", "O\u0308nce '‘(’' "])
def test_nested_quote_membership_does_not_repair_an_invalid_phone_closer(
    policy: str, prefix: str
) -> None:
    phone = "0532 123 45(67')')"
    literal = "sıfır beş üç iki bir iki üç dört beş aç parantez altı yedi kesme kapat parantez kesme kapat parantez"
    source = f"{prefix}{phone}; S ; 5 kg"
    start = len(prefix.encode("utf-8"))
    end = start + len(phone)
    normalizer = Normalizer()
    records: tuple[Issue | FallbackDiagnostic, ...]
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        records = raised.value.issues
    else:
        result = normalizer.normalize(source, ambiguity_policy=policy)
        expected_phone = literal if policy == "fallback" else phone
        assert result.normalized_text == f"{prefix}{expected_phone}; se ; beş kilogram"
        assert result.complete == (policy == "fallback")
        records = result.fallbacks if policy == "fallback" else result.issues
        letter = next(s for s in result.segments if s.rule_id == "letter.name")
        assert dataclasses.astuple(letter) == (
            end + 2,
            end + 3,
            "symbol",
            "se",
            "letter.name",
        )
        assert "".join(s.text for s in result.segments) == result.normalized_text
        if policy == "fallback":
            owner = records[0]
            assert isinstance(owner, FallbackDiagnostic)
            assert owner.attempted_class == "identifier"
            assert owner.original_category == "invalid_expression"
            assert owner.strategy == "literal"
    assert [(record.start_byte, record.end_byte) for record in records] == [
        (start, end)
    ]


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("prefix", ["", "O\u0308nce "])
def test_terminal_singletons_preserve_claims_and_hints_before_address_fields(
    policy: str, prefix: str
) -> None:
    before = f"{prefix}adres No:5 I "
    source = f"{before}{PHONE} Kat:3 S"
    start = len(before.encode("utf-8"))
    end = start + len(PHONE)
    normalizer = Normalizer()
    if policy == "reject":
        with pytest.raises(NormalizationError) as raised:
            normalizer.normalize(source, ambiguity_policy=policy)
        assert raised.value.code == "unresolved"
        assert [(i.start_byte, i.end_byte) for i in raised.value.issues] == [
            (start, end)
        ]
    else:
        result = normalizer.normalize(source, ambiguity_policy=policy)
        phone = PHONE_CASES[0]["fallback"] if policy == "fallback" else PHONE
        assert result.normalized_text == f"{prefix}adres numara beş ı {phone} kat üç se"
        assert result.complete == (policy == "fallback")
        records = result.fallbacks if policy == "fallback" else result.issues
        assert [(record.start_byte, record.end_byte) for record in records] == [
            (start, end)
        ]
        letters = [s for s in result.segments if s.rule_id == "letter.name"]
        assert [(s.start_byte, s.end_byte) for s in letters] == [
            (start - 2, start - 1),
            (len(source.encode("utf-8")) - 1, len(source.encode("utf-8"))),
        ]
        hinted = normalizer.normalize(
            source,
            ambiguity_policy=policy,
            hints=(Hint(start - 2, start - 1, "roman"),),
        )
        assert (
            hinted.normalized_text == f"{prefix}adres numara beş bir {phone} kat üç se"
        )
        assert "".join(s.text for s in hinted.segments) == hinted.normalized_text
    with pytest.raises(NormalizationError) as raised:
        normalizer.normalize(
            source,
            ambiguity_policy=policy,
            hints=(Hint(start, end - 1, "digits"),),
        )
    assert raised.value.code == "invalid_hint"
