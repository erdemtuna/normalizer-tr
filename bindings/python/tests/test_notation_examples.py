import json
from pathlib import Path
from typing import TypedDict

import pytest
from normalizer_tr import Hint, NormalizationError, Normalizer

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures"


class NotationCase(TypedDict):
    text: str
    expected: str


CASES: list[NotationCase] = json.loads(
    (FIXTURES / "notation-examples.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["text"][:30])
@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_complete_primary_sentences(case: NotationCase, policy: str) -> None:
    result = Normalizer().normalize(case["text"], ambiguity_policy=policy)
    assert result.normalized_text == case["expected"]
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    source = case["text"].encode("utf-8")
    cursor = 0
    for segment in result.segments:
        assert segment.start_byte == cursor
        cursor = segment.end_byte
        source[segment.start_byte : cursor].decode("utf-8")
    assert cursor == len(source)
    assert "".join(segment.text for segment in result.segments) == case["expected"]


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_composite_hints_keep_whole_owners_and_original_unicode(policy: str) -> None:
    source = "ö e\u0301 12*833,25 TL"
    start = len("ö e\u0301 ".encode("utf-8"))
    with pytest.raises(NormalizationError) as error:
        Normalizer().normalize(
            source, ambiguity_policy=policy, hints=(Hint(start, start + 2, "cardinal"),)
        )
    assert error.value.code == "invalid_hint"


@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
@pytest.mark.parametrize("prefix", ["", "ö ", "o\u0308 "])
def test_following_digits_hint_keeps_independent_division_ranges(
    prefix: str, policy: str
) -> None:
    source = prefix + "3/4 /12 5/6"
    start = len(prefix.encode("utf-8"))
    result = Normalizer().normalize(
        source,
        ambiguity_policy=policy,
        hints=(Hint(start + 4, start + 7, "digits"),),
    )
    assert result.normalized_text == prefix + "üç bölü dört bir iki beş bölü altı"
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    assert not result.fallback_used
    parts = [
        (s.start_byte, s.end_byte, s.kind, s.text, s.rule_id)
        for s in result.segments
        if start <= s.start_byte and s.end_byte <= start + 7
    ]
    assert parts == [
        (start, start + 1, "cardinal", "üç", "number"),
        (start + 1, start + 2, "symbol", " bölü ", "expression.division"),
        (start + 2, start + 3, "cardinal", "dört", "number"),
        (start + 3, start + 4, "verbatim", " ", "source.verbatim"),
        (start + 4, start + 7, "digits", "bir iki", "digits.hint"),
    ]
    cursor = 0
    for segment in result.segments:
        assert segment.start_byte == cursor
        cursor = segment.end_byte
        source.encode("utf-8")[segment.start_byte : cursor].decode("utf-8")
    assert cursor == len(source.encode("utf-8"))


def test_bad_iban_is_not_certified_and_prose_period_is_not_spoken() -> None:
    source = "IBAN numaranız TR12 0006 4000 0011 2345 6789 01."
    n = Normalizer()
    preserve = n.normalize(source)
    assert not preserve.complete
    assert len(preserve.issues) == 1
    assert preserve.issues[0].start_byte == len("IBAN numaranız ".encode())
    assert preserve.issues[0].end_byte == len(source.encode("utf-8")) - 1
    with pytest.raises(NormalizationError) as error:
        n.normalize(source, ambiguity_policy="reject")
    assert error.value.code == "unresolved"
    assert error.value.issues == preserve.issues
    fallback = n.normalize(source, ambiguity_policy="fallback")
    assert fallback.complete
    assert len(fallback.fallbacks) == 1
    assert not any(segment.kind == "iban" for segment in fallback.segments)
    assert fallback.normalized_text.endswith(".")
    assert not fallback.normalized_text.endswith("nokta")
