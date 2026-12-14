"""Bounded installed facade serialization checks, never latency sampling."""

from __future__ import annotations

import ast
import dataclasses
import inspect
import textwrap
import types
import unittest
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

from benches import python_latency
from scripts.performance_report import validate_input, validate_outcome

if TYPE_CHECKING:
    from typing import Unpack

    from normalizer_tr import NormalizeResult


@dataclasses.dataclass(frozen=True)
class Hint:
    start_byte: int
    end_byte: int
    kind: str


@dataclasses.dataclass(frozen=True)
class Segment:
    start_byte: int
    end_byte: int
    kind: str
    text: str
    rule_id: str


@dataclasses.dataclass(frozen=True)
class Result:
    normalized_text: str
    locale: str = "tr-TR"
    normalizer_id: str = "old"
    complete: bool = True
    segments: tuple[Segment, ...] = ()
    issues: tuple[object, ...] = ()
    fallbacks: tuple[object, ...] = ()

    @property
    def fallback_used(self) -> bool:
        return bool(self.fallbacks)


class Error(Exception):
    code = "limit_exceeded"
    issues = ()
    limit_kind = "result"


class FakeNormalizer:
    """Stands in for the installed facade, which these checks never require."""

    def __init__(self, outcome: Result | Exception) -> None:
        self.outcome = outcome

    def normalize(
        self, _text: str, /, **_options: Unpack[python_latency.Options]
    ) -> NormalizeResult:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return cast("NormalizeResult", self.outcome)


class PythonLatencyTests(unittest.TestCase):
    def setUp(self) -> None:
        module = types.SimpleNamespace(
            Normalizer=object, Hint=Hint, NormalizationError=Error
        )
        stub = patch.dict("sys.modules", {"normalizer_tr": module})
        stub.start()
        self.addCleanup(stub.stop)
        self.api = python_latency.binding()

    def test_success_snapshot_includes_derived_fields_and_lists(self) -> None:
        normalizer = FakeNormalizer(
            Result("ö", segments=(Segment(0, 2, "verbatim", "ö", "text.verbatim"),))
        )
        outcome = self.api.snapshot(normalizer, "ö", {"ambiguity_policy": "preserve"})
        self.assertIsInstance(outcome["result"]["segments"], list)
        self.assertFalse(outcome["result"]["fallback_used"])
        validate_outcome(outcome, "ö", "snapshot", python=True)
        fingerprint = python_latency.fingerprint(
            "ö",
            {
                "ambiguity_policy": "preserve",
                "hints": (self.api.hint(0, 3, "cardinal"),),
            },
        )
        validate_input(fingerprint, "fingerprint", python=True)
        self.assertEqual(fingerprint["options"]["hints"][0]["end_byte"], 3)

    def test_error_snapshot_preserves_message_without_changing_timed_wrapper(
        self,
    ) -> None:
        normalizer = FakeNormalizer(Error("real failure"))
        self.assertEqual(
            self.api.invoke(normalizer, "1", {}), ("limit_exceeded", (), "result")
        )
        snapshot = self.api.snapshot(normalizer, "1", {})
        self.assertEqual(snapshot["message"], "real failure")
        validate_outcome(snapshot, "1", "snapshot", python=True)
        source = inspect.getsource(python_latency.Binding.invoke)
        timed = ast.parse(textwrap.dedent(source))
        self.assertNotIn("snapshot", source)
        self.assertFalse(
            any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("asdict", "dumps")
                for node in ast.walk(timed)
            )
        )

    def test_invalid_setup_exceptions_are_not_defaulted(self) -> None:
        normalizer = FakeNormalizer(ValueError("invalid setup"))
        for function in (self.api.invoke, self.api.snapshot):
            with self.assertRaisesRegex(ValueError, "invalid setup"):
                function(normalizer, "1", {})

    def test_quantiles_preserve_all_outliers(self) -> None:
        value = python_latency.quantiles([*range(1, 100), 10000])
        self.assertEqual(value["count"], 100)
        self.assertEqual(value["p95_ns"], 95)
        self.assertEqual(value["max_ns"], 10000)
