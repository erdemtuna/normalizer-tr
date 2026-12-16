# Compatibility and release levels

The Rust crate, the Python package and the npm package share one version and
follow the same rules. This page defines what each release level can change.
It applies from 0.11.0; see [history](#history) for earlier releases.

## Versioned surfaces

**API.** Public Rust items and signatures, enum variants, the labels returned by
Rust `as_str()` and `NormalizeError::code()`, Serde field names and labels,
Python names and records, Python output labels and error codes (the same
strings as the Rust labels and codes), Python policy names and hint kinds, the
npm ESM API, declarations and labels, policy defaults, limit values, error
variants and limit kinds, and the `normalizer-tr/<version>` format of
`NORMALIZER_ID`.

**Behavior.** For a given input, hints and policy:

- `normalized_text` and `complete`;
- the outcome: a result, Reject's `Unresolved` error, or another error code;
- each segment's kind, original range, text and `rule_id`;
- each issue's category and range, and the number of issues;
- every field of each fallback diagnostic;
- whether a hint is accepted.

Behavior includes the effect of Unicode data and dependency updates.

**Not a contract.** Error message text (Rust `Display`, Python `str(error)`,
JavaScript `message`), issue `explanation` text, the `NORMALIZER_ID` value,
which changes with every release, and performance. Match on error codes and
issue categories instead of text.

### Open enums and labels

`SegmentKind`, `IssueCategory`, `FallbackClass`, `FallbackReason`,
`FallbackStrategy`, `LimitKind`, `NormalizeError` and `HintKind` are
`#[non_exhaustive]`; `AmbiguityPolicy` is exhaustive. A minor release can add a
variant, and with it a label, error code or limit kind in every binding. Match
with a default branch. Removing or renaming a variant or label is a breaking
change.

The typed label aliases follow the same rule. Python's `Literal` aliases and the
TypeScript `ErrorCode` and `LimitKind` unions list the labels of the installed
version and widen in a minor release, so an `assert_never` or `never`
exhaustiveness check can stop type-checking after an upgrade. The TypeScript
result-label aliases also accept any string, so later labels type-check.

### Output records

A minor release can add a field to an output record: the Rust result and
diagnostic structs, whose fields are private behind accessors, their Serde
objects, the Python records and the npm result objects. Removing or renaming a
field, or changing its type, is a breaking change.

Python appends a new field with a default, so construct Python records by
keyword. Serde and JavaScript consumers should ignore unknown fields.
TypeScript code that builds result objects itself, such as a test double, may
need to add the new property.

### Rule identifiers

A `rule_id` is dot-separated lowercase ASCII alphanumeric words. The first word
names the reading family: `number`, `date.gregorian`, `iban.tr.mod97`. New readings can
add identifiers. Renaming, splitting or merging an identifier is a behavior
change, and the changelog lists the old and new values.

## Release levels

| Change | Before 1.0 | From 1.0 |
|---|---|---|
| Breaking API change, such as a new variant in an exhaustive enum, a renamed label, a changed default or a lowered limit | minor | major |
| New variant in a `#[non_exhaustive]` enum, with its label, error code or limit kind | minor | minor |
| New field in an [output record](#output-records) | minor | minor |
| Intentional behavior change | minor | minor |
| Higher minimum Rust, Python or Node.js version | minor | minor |
| Backward-compatible API addition | minor or patch | minor |
| Change that leaves the behavior surface unchanged, such as performance, packaging, documentation or error message text | patch | patch |

Patch releases never change behavior. The only exception is an input that
previously panicked or returned an internal error and now normalizes: it returns
a result or a documented error, such as Reject's unresolved error.

Recognition can widen. When a new reading claims a larger span, a hint that
selected part of it starts returning `invalid_hint`. This is a behavior change,
not an API break. Callers that pass hints should handle `invalid_hint`.

## Changelog

Each release entry opens with a sentence stating whether normalized text and
diagnostics changed. `### Breaking changes` and `### Behavior changes` are
reserved headings and come first, in that order. Behavior entries name the
affected inputs, with the old and new outcome for each policy that differs.
Higher minimum runtime versions are listed in the entry as well.

CI fails a pull request whose shared fixture outcomes change without an edit to
the Unreleased `Behavior changes` section; removing an unreleased entry counts
when the pull request reverts that change. CI also fails whenever the head
panics on a fixture. Release preflight rejects a patch release that lists
either reserved section and, from 1.0, a non-major release with breaking
changes. The checks cover the shared fixtures only, so review still decides.

A fix for the patch exception goes under another heading, such as `### Fixes`.
The CI check does not require a behavior entry for an outcome that panicked or
returned an internal error at the base and no longer does.

## Upgrading and caching

- Key cached audio on `normalized_text` together with your voice and model
  settings. A behavior change then only causes cache misses.
- If you key on input text, include the `major.minor` version. Readings change
  only when it changes.
- To hold readings fixed, accept patch releases only: Cargo `"~1.2"`, pip
  `~=1.2.0`, npm `"~1.2.0"`. Before 1.0, Cargo `"0.11"` and npm `"^0.11.0"`
  already stop at the next minor release; pip needs `~=0.11.0`.
- Before moving to a new minor release, read its behavior changes and
  regenerate golden or snapshot outputs.

## History

Releases before 0.11.0 predate this policy. Readings and diagnostics changed in
most minor releases and in the 0.8.2 patch release; the 0.8.1 and 0.10.0 notes
state that no intentional reading change was made. The [changelog](../CHANGELOG.md)
describes each change.
