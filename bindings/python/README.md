# Python binding

Distribution `normalizer-tr`; import `normalizer_tr`, native submodule
`normalizer_tr._native`. This is the Python bridge to the Rust engine, not a
second implementation. This guide follows the repository API; see the
[changelog](../../CHANGELOG.md) for release status and migration notes.

## Install

```text
python -m pip install normalizer-tr
```

Wheels support ordinary CPython 3.11–3.15 on Windows/Linux x64 and macOS
x64/arm64. Linux requires glibc 2.28+; macOS requires 12.0+. Release wheels are
built with Rust 1.99.0, but compatible wheels need no Rust compiler to install.
ABI3, PyPy, free-threaded Python and other architectures are not promised.
Import/use needs no Torch, model folder, credentials, network or Python
normalization subprocess.

## Build from source

Building the published sdist, when no compatible wheel exists, requires Rust
1.94 or newer. A repository checkout uses the toolchain pinned in
`rust-toolchain.toml` (1.99.0). On Windows, also install the MSVC C++ build
tools. From a repository checkout on Windows, in PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\bindings\python
.\.venv\Scripts\python.exe -X utf8 .\bindings\python\examples\showcase.py
```

This builds a wheel locally. To install an existing compatible wheel, use
`python -m pip install --no-deps <wheel-path>`. Only source builds require Rust.

## API

```python
from normalizer_tr import Normalizer, Hint, NormalizationError, NORMALIZER_ID

n = Normalizer()
assert n.normalizer_id == NORMALIZER_ID
r = n.normalize("25 TL; 1.234")
assert r.normalized_text == "yirmi beş Türk lirası; 1.234"
assert not r.complete
assert (r.issues[0].start_byte, r.issues[0].end_byte) == (7, 12)
assert n.normalize("IV", hints=(Hint(0, 2, "roman"),)).normalized_text == "dört"
try:
    n.normalize("1.234", ambiguity_policy="reject")
except NormalizationError as error:
    assert error.code == "unresolved"
    assert error.issues
```

`Normalizer()` takes no arguments. `normalizer_id` identifies the package/build;
it does not select behavior. Results expose `normalized_text`, `locale`,
`normalizer_id`, `complete`, and a `fallback_used` property derived from
`fallbacks`. The three collections are immutable tuples of frozen records:

| Collection | Record fields |
|---|---|
| `segments` | `start_byte`, `end_byte`, `kind`, `text`, `rule_id` |
| `issues` | `start_byte`, `end_byte`, `category`, `explanation` |
| `fallbacks` | `start_byte`, `end_byte`, `attempted_class`, `reason`, `original_category`, `strategy` |

A minor release can append a defaulted field, so construct records by keyword
(see [output records](../../docs/compatibility.md#output-records)).

Labels are typed with exported `Literal` aliases: `SegmentKind`, `IssueCategory`,
`FallbackClass`, `FallbackReason`, `FallbackStrategy`, `ErrorCode` and `LimitKind`.
Each lists the installed version's labels; a minor release can add labels.

All offsets are half-open **original UTF-8 bytes**, not Python character indices.
A composite expression can produce multiple segments, but a hint must still
cover the whole expression.

### Policies and readings

`ambiguity_policy="preserve"` (default) keeps unresolved spans and reports
issues. `"reject"` raises `NormalizationError` instead of returning a partial
result. `"fallback"` keeps resolved readings and renders unresolved notation
and symbols. A successful fallback reports its assumptions in `fallbacks`:

```python
r = n.normalize("00042; hello🙂", ambiguity_policy="fallback")
assert r.normalized_text == "sıfır sıfır sıfır dört iki; hello gülümseyen yüz"
assert r.complete and r.fallback_used and not r.issues
```

Approved initialisms and exact foreign names use primary readings in every
policy, not fallback records:

```python
r = n.normalize("SGK'ya; GitHub Copilot'ın", ambiguity_policy="reject")
assert r.normalized_text == "se ge kaya; git hab ko paylıtın"
assert r.complete and not r.fallback_used
assert r.segments[-1].kind == "pronunciation"
assert r.segments[-1].rule_id == "pronunciation.name"
```

Aliases are Turkish-readable text, not phonemes. [Approved names](../../docs/normalization.md#approved-foreign-names)
accept [validated suffixes](../../docs/normalization.md#nominal-suffixes):
`iPhone'umdan` reads `ayfonumdan`. Fallback reports an invalid name suffix
with `attempted_class="pronunciation"` rather than repairing it.

[Standalone uppercase letters](../../docs/normalization.md#standalone-uppercase-letters)
also receive primary readings, including unmarked initials such as
`S Yılmaz` -> `se Yılmaz`:

```python
r = n.normalize("C vitamini")
assert r.normalized_text == "ce vitamini"
assert r.complete and not r.fallback_used
assert r.segments[0].kind == "symbol"
assert r.segments[0].rule_id == "letter.name"
```

Abbreviations have `kind="abbreviation"`; valid Roman hints take precedence.
Completion does not certify factual validity, redaction or voice quality.
See the [normalization reference](../../docs/normalization.md) for supported
formats and [fallback diagnostics](../../docs/fallback.md#diagnostics-and-serialization)
for Python and Rust Serde naming.

### Arguments and errors

`normalize(text, *, ambiguity_policy="preserve", hints=(), cancellation=None,
deadline_ms=None)` accepts a `str`, a sequence of `Hint` objects, an optional
`CancellationToken` and an optional integer deadline of 1–60000 ms.
Python checks argument types and option values before normalization.
For example, `deadline_ms=True` raises `TypeError`, while `deadline_ms=0`
raises `ValueError`. Booleans are not valid hint coordinates either.

Hint kinds are `cardinal`, `digits`, `date`, `time`, `ordinal`, `roman`, `range`,
`telephone` and `electronic`. Rust validates whole spans, grapheme boundaries,
overlap and content.

Invalid text or hint spans raise `NormalizationError` instead of returning a
partial result.
An unpaired surrogate in the input gives `code="invalid_input"`. For `"ü12"`,
`Hint(1, 4, "cardinal")` is valid to construct but gives `code="invalid_hint"`
when applied: byte 1 is inside `ü`.

`NormalizationError` exposes `code`, immutable `issues` and `limit_kind`.
Other codes are `invalid_configuration`, `limit_exceeded`, `cancelled`,
`deadline_exceeded`, `unresolved` and `internal`. An `unresolved` error carries
issues but no normalized result. Codes and result labels are open sets: a minor
release can add values, so keep a default branch when matching them.

`str(error)` and issue `explanation` text are human-readable, not a stable
contract, and may change in any release. Match on `code`, `limit_kind` and issue
`category` instead of parsing text. Readings, diagnostics and Python labels
follow the [compatibility policy](../../docs/compatibility.md).

`CancellationToken.cancel()` signals associated ongoing and later calls.
`token.is_cancelled()` returns a read-only snapshot of that explicit signal, shared
across threads; it does not replace cooperative checks. Deadline expiry raises
`code="deadline_exceeded"` while the token still reports `False`; when the token
is cancelled and the deadline has also expired, `code="cancelled"` wins.
Native work executes pure Rust detached from the interpreter after copying/validating
arguments; records marshal afterward.

Deadlines and cancellation are cooperative, not hard call-duration limits.
See [hints, coordinates and errors](../../docs/normalization.md#hints-coordinates-and-errors).

## Development and verification

See [CONTRIBUTING](../../CONTRIBUTING.md#set-up) for pinned development tools
and installed-wheel tests. To build a release wheel after installing those tools:

```powershell
.\.venv\Scripts\python.exe -m maturin build --release --locked --manifest-path .\bindings\python\Cargo.toml --interpreter .\.venv\Scripts\python.exe --out .\target\wheels
```

Follow the [full verification procedure](../../CONTRIBUTING.md#full-verification)
for package inspection, clean-environment consumers, audits and measurements.

The wheel contains facade/stubs/py.typed/native binary/SBOM and complete owned/
upstream notices only. No speech integration, model weights, network code or credentials.
External code/model redistribution rights remain separate and unestablished.
