from collections.abc import Sequence
from typing import final

from ._labels import (
    FallbackClass,
    FallbackReason,
    FallbackStrategy,
    IssueCategory,
    SegmentKind,
)

__all__ = [
    "BUILD_VERSION",
    "NORMALIZER_ID",
    "CancellationToken",
    "NativeNormalizationError",
    "NativeNormalizer",
]

NORMALIZER_ID: str
BUILD_VERSION: str

class NativeNormalizationError(Exception): ...

@final
class CancellationToken:
    def __init__(self) -> None: ...
    def cancel(self) -> None: ...
    def is_cancelled(self) -> bool: ...

@final
class NativeNormalizer:
    @property
    def normalizer_id(self) -> str: ...
    def __init__(self) -> None: ...
    def normalize(
        self,
        text: str,
        policy: str,
        hints: Sequence[tuple[int, int, str]],
        token: CancellationToken | None = None,
        deadline_ms: int | None = None,
    ) -> tuple[
        str,
        str,
        str,
        bool,
        list[tuple[int, int, SegmentKind, str, str]],
        list[tuple[int, int, IssueCategory, str]],
        list[
            tuple[
                int,
                int,
                FallbackClass,
                FallbackReason,
                IssueCategory | None,
                FallbackStrategy,
            ]
        ],
    ]: ...
