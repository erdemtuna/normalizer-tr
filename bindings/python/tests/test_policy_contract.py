import json
import re
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest
from normalizer_tr import (
    FallbackDiagnostic,
    Hint,
    HintKind,
    Issue,
    NormalizationError,
    Normalizer,
)


class HintRecord(TypedDict):
    start: int
    end: int
    kind: HintKind


class PolicyCase(TypedDict):
    id: str
    text: str
    expected: NotRequired[str]
    kind: NotRequired[str]
    hint: NotRequired[HintRecord]
    category: NotRequired[str]
    fallback: NotRequired[str]
    fallback_class: NotRequired[str]
    strategy: NotRequired[str]


FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures"
GROUPS: list[str] = json.loads(
    (FIXTURES / "policy-contract.json").read_text(encoding="utf-8")
)
CASES: list[PolicyCase] = [
    case
    for group in GROUPS
    for case in json.loads((FIXTURES / group).read_text(encoding="utf-8"))
]


def label(value: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_shared_public_policy_contract(case: PolicyCase, policy: str) -> None:
    text = case["text"]
    hint = case.get("hint")
    hints = () if hint is None else (Hint(hint["start"], hint["end"], hint["kind"]),)
    n = Normalizer()
    if "category" in case and policy == "reject":
        with pytest.raises(NormalizationError) as error:
            n.normalize(text, ambiguity_policy=policy, hints=hints)
        assert error.value.code == "unresolved"
        assert error.value.issues == n.normalize(text, hints=hints).issues
        return
    result = n.normalize(text, ambiguity_policy=policy, hints=hints)
    if "category" in case:
        expected = case["fallback"] if policy == "fallback" else text
        records: tuple[Issue | FallbackDiagnostic, ...] = (
            result.fallbacks if policy == "fallback" else result.issues
        )
        assert len(records) == 1
        record = records[0]
        assert (record.start_byte, record.end_byte) == (0, len(text.encode("utf-8")))
        assert isinstance(record, FallbackDiagnostic) == (policy == "fallback")
        if isinstance(record, FallbackDiagnostic):
            assert record.attempted_class == label(case["fallback_class"])
            assert record.strategy == label(case["strategy"])
            assert record.original_category == label(case["category"])
        else:
            assert record.category == label(case["category"])
    else:
        expected = case["expected"]
        assert not result.issues
        assert not result.fallbacks
        if "kind" in case:
            assert len(result.segments) == 1
            assert result.segments[0].kind == label(case["kind"])
    assert result.normalized_text == expected
    assert result.complete == ("category" not in case or policy == "fallback")
    assert result.fallback_used == bool(result.fallbacks)
    source = text.encode("utf-8")
    cursor = 0
    for segment in result.segments:
        assert segment.start_byte == cursor
        cursor = segment.end_byte
        if segment.kind in ("verbatim", "unresolved"):
            assert segment.text == source[segment.start_byte : cursor].decode("utf-8")
    assert cursor == len(source)
    assert "".join(segment.text for segment in result.segments) == expected


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case["id"].startswith("identifier-quantity-form-")],
    ids=lambda case: case["id"],
)
@pytest.mark.parametrize("policy", ["preserve", "reject", "fallback"])
def test_quantity_forms_keep_primary_cardinal_provenance(
    case: PolicyCase, policy: str
) -> None:
    ranges = {
        "Kimlik ücretiniz 250000": (18, 24),
        "Dosya bedeliniz 250000": (16, 22),
        "Referans sayınız 250000": (19, 25),
        "Kimlik ücreti 250000": (15, 21),
        "Dosya bedeli 250000": (13, 19),
        "Referans sayısı 250000": (18, 24),
    }
    result = Normalizer().normalize(case["text"], ambiguity_policy=policy)
    assert result.normalized_text == case["expected"]
    assert result.complete
    assert not result.issues
    assert not result.fallbacks
    assert not result.fallback_used
    prefix, number = result.segments
    start, end = ranges[case["text"]]
    assert (prefix.start_byte, prefix.end_byte, prefix.kind) == (0, start, "verbatim")
    assert prefix.text == case["text"].encode("utf-8")[:start].decode("utf-8")
    assert (number.start_byte, number.end_byte) == (start, end)
    assert number.kind == "cardinal"
    assert number.rule_id == "number"
