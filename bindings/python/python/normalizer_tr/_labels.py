"""Result and error labels reported by this installed version.

Each alias lists the exact labels this version can report. The sets are open:
a later minor release can add labels, so keep a default branch when matching.
"""

from typing import Literal

SegmentKind = Literal[
    "verbatim",
    "unresolved",
    "cardinal",
    "ordinal",
    "decimal",
    "digits",
    "percent",
    "money",
    "unit",
    "date",
    "time",
    "abbreviation",
    "range",
    "telephone",
    "iban",
    "roman",
    "electronic",
    "symbol",
    "fallback",
    "pronunciation",
]
IssueCategory = Literal[
    "ambiguous",
    "invalid_expression",
    "protected_identifier",
    "unsupported",
    "unknown_abbreviation",
]
FallbackClass = Literal[
    "number",
    "date",
    "time",
    "percent",
    "quantity",
    "abbreviation",
    "identifier",
    "roman",
    "electronic",
    "expression",
    "symbol",
    "pronunciation",
]
FallbackReason = Literal[
    "missing_intent",
    "leading_zeroes",
    "invalid_form",
    "protected_identifier",
    "unsupported_form",
    "unapproved_abbreviation",
    "unhandled_symbol",
]
FallbackStrategy = Literal[
    "preferred_number",
    "preferred_date",
    "preferred_time",
    "surface_date",
    "surface_time",
    "literal",
    "unicode_code_point",
]
LimitKind = Literal["input", "hints", "candidates", "result"]
ErrorCode = Literal[
    "invalid_input",
    "invalid_hint",
    "invalid_configuration",
    "limit_exceeded",
    "cancelled",
    "deadline_exceeded",
    "unresolved",
    "internal",
]
