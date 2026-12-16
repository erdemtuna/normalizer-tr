import json
from pathlib import Path
from typing import assert_type, get_args

import normalizer_tr
import pytest
from normalizer_tr import (
    ErrorCode,
    FallbackClass,
    FallbackReason,
    FallbackStrategy,
    IssueCategory,
    LimitKind,
    NormalizationError,
    Normalizer,
    SegmentKind,
)

MANIFEST = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "labels.json"
ALIASES: dict[str, object] = {
    "segment_kind": SegmentKind,
    "issue_category": IssueCategory,
    "fallback_class": FallbackClass,
    "fallback_reason": FallbackReason,
    "fallback_strategy": FallbackStrategy,
    "limit_kind": LimitKind,
    "error_code": ErrorCode,
}


def test_label_aliases_match_the_core_manifest() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest.keys() == ALIASES.keys()
    for key, alias in ALIASES.items():
        assert list(get_args(alias)) == manifest[key], key
    for name in (
        "SegmentKind",
        "IssueCategory",
        "FallbackClass",
        "FallbackReason",
        "FallbackStrategy",
        "LimitKind",
        "ErrorCode",
    ):
        assert name in normalizer_tr.__all__


def test_records_and_errors_are_typed_with_the_aliases() -> None:
    n = Normalizer()
    result = n.normalize("25 TL; AB12; 🫠", ambiguity_policy="fallback")
    segment, fallback = result.segments[0], result.fallbacks[0]
    assert_type(segment.kind, SegmentKind)
    assert_type(fallback.attempted_class, FallbackClass)
    assert_type(fallback.reason, FallbackReason)
    assert_type(fallback.original_category, IssueCategory | None)
    assert_type(fallback.strategy, FallbackStrategy)
    assert segment.kind == "money"
    preserved = n.normalize("1.234")
    assert_type(preserved.issues[0].category, IssueCategory)
    with pytest.raises(NormalizationError) as error:
        n.normalize("a" * (32 * 1024 + 1))
    assert_type(error.value.code, ErrorCode)
    assert_type(error.value.limit_kind, LimitKind | None)
    assert (error.value.code, error.value.limit_kind) == ("limit_exceeded", "input")
    assert not _is_unreported_kind(segment.kind)


def _is_unreported_kind(kind: SegmentKind) -> bool:
    # The parameter is not narrowed, so strict mypy compares against the whole
    # alias: an unused ignore would mean the alias accepts "currency".
    return kind == "currency"  # type: ignore[comparison-overlap]
