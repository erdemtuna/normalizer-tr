# Fallback policy

`ambiguity_policy="fallback"` / `AmbiguityPolicy::Fallback` opts into
source-faithful rendering. Existing valid readings and hints retain precedence.
Preserve remains the default. Fallback does not relax Reject's strictness or
mask engineering errors.

This guide follows repository behavior; see the [changelog](../CHANGELOG.md)
for release status and migration notes.

The policy prefers clear source formats, then literal letters/digits/symbols,
then conventional Unicode `U+...` identifiers spoken character by character.
It does not repair logical errors, strip controls, invent abbreviation meanings,
reinterpret bare Roman letters or infer mathematics/ordinals from punctuation.

Successful fallback returns `complete=true`, no unresolved `issues`, and
separate immutable `fallbacks` diagnostics with original UTF-8 ranges. The
`fallback_used` getter/property is derived from that collection. Completion
does not certify factual truth, account/checksum validity, privacy or model
vocabulary/pronunciation compatibility.

Fallback-generated segments have kind `Fallback` / `"fallback"` and a
`source.fallback` rule identifier. The strategy is carried in the diagnostic.
Invalid source-shaped dates or identifiers are never labelled as validated
calendar/checksum results.

| Source | Fallback reading | Strategy |
|---|---|---|
| `1.234` | `bin iki yüz otuz dört` | Preferred number |
| `00042` | `sıfır sıfır sıfır dört iki` | Literal |
| `IV` | `ı ve` | Literal, not a Roman numeral guess |
| `10-15` | `on tire on beş` | Literal, not an inferred range |
| `40.03.2026` | `kırk Mart iki bin yirmi altı` | Surface date, still invalid |
| `saat 25:70` | `saat yirmi beş yetmiş` | Surface time, still invalid |
| `12:30` | `on iki otuz` | Preferred clock format, validated components |
| `hello🙂` | `hello gülümseyen yüz` | Literal (named symbol) |
| `🫠` | `unikod u artı bir fe a e sıfır` | Unicode code point U+1FAE0 |

An invalid month is not given an invented month name; its notation is literal.
An invalid suffix is not repaired: the delimiter and suffix remain literal
parts. Account/identifier digits are spelled, including zeros, without checksum
certification. Fallback reads ambiguous or invalid day-first slash dates
literally, not as PreferredDate or SurfaceDate. A valid year-first slash date
has [primary intent](normalization.md#dates-clocks-and-abbreviations).

## Source boundaries

Fallback preserves the boundaries of primary claims, including failed compounds
with their original failure categories. It can also claim symbols in otherwise
verbatim text: only Fallback reports the emoji in `hello🙂world` at `[5,9)`.

A hint cannot cut a validated expression, even if it produces several
segments. A failed [multiplication chain](normalization.md#multiplication)
stays whole; [address fields](normalization.md#address-fields) are independent,
so a valid neighboring field can still normalize.

For a standalone zero-padded code, the sentence period stays outside the
expression: `0042.` reads `sıfır sıfır dört iki.` with a
`leading_zeroes` diagnostic over the digits alone. A trailing group in an
account cannot escape as an ordinal or money reading.

The [telephone rules](normalization.md#phones-ibans-and-romans) determine
which suffixes and punctuation belong to the phone. For `0532 123 45 67'den`,
Preserve keeps the source with one issue over `[0,18)`; Reject reports the
same issue without a result. Fallback reads
`sıfır beş üç iki bir iki üç dört beş altı yedi kesme de e ne` with one
Identifier / InvalidForm / InvalidExpression / Literal diagnostic over `[0,18)`.
A non-composing mark in the tail can require the UnicodeCodePoint strategy
without splitting the phone into separate fallback records.

Valid [money and units](normalization.md#currencies-units-and-ranges) need no
fallback records. In a failed quantity, approved labels are recognized in
numeric context before symbol or letter splitting: `01 °C` reads
`sıfır bir derece Santigrat` with an InvalidForm diagnostic, not a validated
Unit segment. Bare `V`/`GB` do not gain unit meanings.

[Initialisms](normalization.md#abbreviations-and-initialisms) and
[approved names](normalization.md#approved-foreign-names) with valid suffixes
receive primary readings, such as `SGK’ya` -> `se ge kaya` and `ChatGPT'ye` ->
`çet ci pi tiye`. A rejected suffix makes the whole expression literal:
`Claude'ye` keeps the attempted class `Pronunciation`, original issue category
and full range. Fallback does not choose a different pronunciation to fit the suffix.

Unknown uppercase prose (`ABC`) stays verbatim. A [standalone letter](normalization.md#standalone-uppercase-letters)
such as `V` reads `ve` as a primary Symbol (`letter.name`) without a fallback
record. Identifiers such as `AB12` and uncued Roman `IV` retain literal readings.
[Paired quotes and list punctuation](normalization.md#quotation-and-list-boundaries)
outside an expression stay punctuation. A closing quote is not spoken as
`kesme` or included in the enclosed expression's diagnostic range.

## Diagnostics and serialization

Rust exposes `fallbacks()` and derived `fallback_used()`. Each immutable record
contains `range`, `attempted_class`, `reason`, `original_category` and `strategy`.
The original category is `None` for symbols which primary recognition never
claimed. Source values are not duplicated in diagnostics.

Optional Rust Serde serializes ranges as `{"start":...,"end":...}` and enum
variants in Rust casing, for example `"SurfaceDate"`. It includes a computed
`fallback_used` field. The Python facade uses frozen dataclasses, flat
`start_byte`/`end_byte` fields and snake-case labels such as `"surface_date"`.
`dataclasses.asdict()` includes stored fields; `fallback_used` is a property,
so explicitly add it if needed when exporting Python records.

For names, distinguish the segment from the attempted class. A successful
alias has `SegmentKind::Pronunciation` and rule `pronunciation.name`. A failed
name has a Fallback segment and `FallbackClass::Pronunciation`. Serde uses
`"Pronunciation"` for either enum value; Python uses `"pronunciation"` for
segment `kind` or diagnostic `attempted_class`, respectively.

All [input, hint, cancellation/deadline and resource checks](normalization.md#hints-coordinates-and-errors) apply.
The 512 KiB logical result budget counts fallback records and both owned text
copies; amplified literals may fail with a real result-limit error.

Fallback support incorporates parts of
[Canberk's contribution](https://github.com/erdemtuna/normalizer-tr/pull/1).
Internal responsibility boundaries are in [CONTRIBUTING](../CONTRIBUTING.md#code-layout).
