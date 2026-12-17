# Changelog

Entries describe versioned changes and migration requirements.
Release levels follow the [compatibility policy](docs/compatibility.md). Each
entry opens with whether normalized text and diagnostics changed; the reserved
`### Breaking changes` and `### Behavior changes` sections come first. Entries
before 0.11.0 predate the policy and use free-form headings.
For publishing instructions, see [CONTRIBUTING](CONTRIBUTING.md#releasing).
Platform requirements are in the [README](README.md) and
[Python installation guide](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/python/README.md#install).

## Unreleased

## 0.11.1 - 2026-12-17

Normalized text and diagnostics are unchanged; cached audio and golden outputs
stay valid. No Rust, Python or JavaScript API changes. Package and build identity
becomes `0.11.1`, including `normalizer-tr/0.11.1`.

### Package metadata and discoverability

- PyPI metadata adds keywords, the Developers, Turkish, Speech and Linguistic
  classifiers, and Homepage, Documentation and Changelog links.
- crates.io metadata adds the `speech` keyword and the playground as homepage.
- npm metadata adds keywords, a homepage and the issue tracker.
- The playground site publishes [`llms.txt`](https://erdemtuna.dev/normalizer-tr/llms.txt)
  and `llms-full.txt`, generated from the README, binding guides, reference
  documents and this changelog on `main`.
- `context7.json` limits Context7 indexing to user documentation.

## 0.11.0 - 2026-12-17

Normalized text and diagnostics change for the inputs listed under Behavior
changes; regenerate cached audio keyed by input text and golden outputs. Rust,
Python and JavaScript callers need the migrations under Breaking changes:
deadline expiry is a separate error, Rust enums gain `#[non_exhaustive]` and
`NormalizeOptions` fields become private. Python wheels add CPython 3.15.
Package and build identity becomes `0.11.0`, including `normalizer-tr/0.11.0`.

### Breaking changes

- **Deadline expiry is a separate error.** `NormalizeError::DeadlineExceeded`
  (Python `code="deadline_exceeded"`, JavaScript `code: "DeadlineExceeded"`) now
  reports an expired monotonic deadline. `Cancelled` (`"cancelled"`) means
  explicit cancellation only; when a call is cancelled and its deadline has also
  expired, `Cancelled` wins. Code that treated `Cancelled` as "cancelled or timed
  out" must also handle the new error. The npm API has no deadline and never
  reports this code, but its declared `code` union gains `"DeadlineExceeded"` to
  match the core, so a TypeScript `never` exhaustiveness check over `code` needs
  a new branch.
- **Rust enums are open.** `SegmentKind`, `IssueCategory`, `FallbackClass`,
  `FallbackReason`, `FallbackStrategy`, `LimitKind`, `NormalizeError` and
  `HintKind` are `#[non_exhaustive]`, so later minor releases can add variants.
  Add a wildcard arm to `match` expressions on them. `AmbiguityPolicy` stays
  exhaustive. Serde labels, Python strings and JavaScript codes are unchanged.
- **Python and JavaScript labels are open sets.** New segment kinds, issue
  categories, fallback labels, error codes and limits can appear in minor
  releases. Keep a default branch when matching them. The TypeScript error-code
  and limit unions stay closed per release, so a `never` exhaustiveness check may
  need a new branch after an upgrade.
- **`NormalizeOptions` fields are private.** Replace struct literals and field
  access with the builder and accessors added in this release:

  ```rust
  // Before
  let options = NormalizeOptions { ambiguity_policy: AmbiguityPolicy::Reject, ..Default::default() };
  // After
  let options = NormalizeOptions::default().with_ambiguity_policy(AmbiguityPolicy::Reject);
  ```

  Use `with_hints(vec)` instead of assigning or pushing to `hints`, and
  `ambiguity_policy()` and `hints()` to read them. Defaults are unchanged.

### Behavior changes

- Update the Rust core's Unicode-segmentation dependency to 1.14.0, moving grapheme
  segmentation from Unicode 17 to Unicode 18, the version the locked
  Unicode-normalization 0.1.26 already uses. Under Unicode 18's relaxed GB9c rule, an
  Indic conjunct linker such as U+094D joins a following consonant without a
  preceding consonant, and newly assigned characters segment by their Unicode 18
  properties. For such text only, grapheme source ranges, accepted hint boundaries,
  and Fallback readings and diagnostics can change: `Dr.` followed by U+094D U+0915
  is now one verbatim segment under every policy instead of a Fallback code-point
  reading. Public signatures, policy defaults and other readings are unchanged.

### Release levels

- Document which release level each change needs in
  [compatibility](docs/compatibility.md): patch releases never change readings or
  diagnostics, intended behavior changes are minor releases, and API breaks are
  minor before 1.0 and major afterward. Issue `explanation` text is not a stable
  contract; `rule_id` values are, and the guide documents their format. It also
  gives cache-key and version-pinning guidance for consumers that store audio.
- A minor release can add a field to Rust result and diagnostic structs, their
  Serde objects, Python records and npm result objects; removing, renaming or
  retyping a field is breaking. New Python fields are appended with a default,
  so construct records by keyword, and Serde and JavaScript consumers should
  ignore unknown fields. See
  [output records](docs/compatibility.md#output-records).
- The public behavior comparison in CI now fails when fixture outcomes change
  without an edit to the Unreleased `Behavior changes` section, or when the head
  panics on a fixture. A fixed panic or internal error is exempt, as the patch
  exception. Publishing preflight rejects a patch release that lists behavior or
  breaking changes.

### Error messages

- `NormalizeError::LimitExceeded` display text, Python `str(error)` and the npm
  `message` now identify the exceeded limit: input length, hint count, candidate
  records or result allocation. Error message text is human-readable, not a
  stable contract, and may change in any release. Match on the error variant and
  `LimitKind` in Rust, `code` and `limit_kind` in Python, or `code` and `limit` in
  JavaScript instead of parsing the message. Structured codes and labels are
  unchanged.

### Rust API

- Add `SourceRange::len`, `is_empty`, conversion to `Range<usize>`, and `Hash`,
  `PartialOrd` and `Ord` implementations. Ordering is lexicographic by `(start, end)`;
  reversed ranges have zero length and are empty. The constructor remains unchecked,
  and normalization still validates hints. No migration is needed.
- Add `NormalizeOptions::with_ambiguity_policy`, `with_hints`, and the
  `ambiguity_policy()` and `hints()` accessors. `with_hints` replaces the hints and
  accepts a `Vec` without copying it; it does not validate them.
- Add `as_str()` on `SegmentKind`, `IssueCategory`, `FallbackClass`,
  `FallbackReason`, `FallbackStrategy` and `LimitKind`, and
  `NormalizeError::code()`. They return the lowercase labels and codes the Python
  binding already reports, such as `"unknown_abbreviation"` and `"limit_exceeded"`.
  The Python binding now maps through them; its labels are unchanged.
- With the `serde` feature, `LimitKind` now implements `Serialize` as its variant
  name, such as `"Input"`, the label the npm package already reports. The WASM
  binding serializes limits through it instead of a hand-written table.

### Cancellation state

- Add `WorkControl::is_cancelled()` in Rust and `CancellationToken.is_cancelled()`
  in Python as read-only snapshots of explicit cancellation, excluding deadline
  expiry. Deadline expiry now has its own error (see Breaking changes above).
- Add `WorkControl::with_deadline()` to share a cancellation signal with an
  independent deadline. Python uses this instead of tracking active calls in a
  separate registry.

### Rust result ownership

- Add `NormalizeResult::into_normalized_text()` to take the emitted `String`
  without copying its buffer. The method consumes the result and discards its
  segments, diagnostics and other metadata; existing borrowed accessors and
  serialized fields are unchanged.

### Python typing and development tooling

- Include the existing `HintKind` literal alias in `normalizer_tr.__all__`;
  it was already importable by name.
- Export `Literal` aliases `SegmentKind`, `IssueCategory`, `FallbackClass`,
  `FallbackReason`, `FallbackStrategy`, `ErrorCode` and `LimitKind`, and use them
  for record fields, `NormalizationError.code` and `limit_kind`, so type checkers
  can flag misspelled labels. Each lists the installed version's labels; later
  minor releases can add labels. Runtime values, runtime validation and record
  shapes are unchanged. Type checkers now require these aliases, or a `cast`,
  when constructing `Segment`, `Issue` or `FallbackDiagnostic` from a plain
  `str`; `NormalizationError` still accepts `str`.
- The npm declarations export the same aliases with Rust/Serde names. Result label
  aliases also accept any string, so later labels type-check; `ErrorCode` and
  `LimitKind` are closed per release. A parity test checks the Python and
  TypeScript aliases and the measurement tooling against the core labels.
- Convert result text directly from borrowed Rust strings to Python strings,
  removing redundant text copies and the intermediate Rust segment-record vector.
  Python result fields and native record shapes are unchanged.
- Mark the native `CancellationToken` and `NativeNormalizer` stubs `@final` and
  declare the native module's `__all__`, matching the compiled extension; CI now
  verifies the shipped stubs with `mypy.stubtest` on CPython 3.11, 3.13 and 3.15.
- Development checks run mypy in strict mode across the binding, its tests,
  scripts and benchmarks, a broader explicit Ruff rule set, and strict pytest
  with warnings as errors. Configuration moves to the root `pyproject.toml`.
- The development environment uses uv: exact tool pins live in PEP 735 dependency
  groups and a hashed, cross-platform `uv.lock` replaces the pip-tools
  `requirements-dev` files; CI jobs sync only the groups they need.
- Manual **Performance evidence** dispatch no longer accepts a `base` input. It
  measures the dispatched ref against the newest earlier `vX.Y.Z` release on
  `main`. Remove `-f base=...` from `gh workflow run performance.yml` automation;
  compare other bases with the [local procedure](PERFORMANCE.md#run-a-comparison).
- Development commands moved into packages by responsibility. Update local
  automation to use the new module after `python -m`; arguments are unchanged.
  The former entry points were removed. See [current checks](CONTRIBUTING.md#checks).

| Former module | Current module |
| --- | --- |
| `scripts.ci_checks` | `scripts.ci.checks` |
| `scripts.compare_contracts` | `scripts.verification.contracts` |
| `scripts.verification` | `scripts.verification.run` |
| `scripts.compare_performance` | `scripts.performance.compare` |
| `scripts.release_artifacts` | `scripts.release.artifacts` |
| `scripts.check_wasm` | `scripts.wasm.check` |
| `scripts.wasm_package` | `scripts.wasm.package` |
| `scripts.build_playground` | `scripts.wasm.build_playground` |
| `scripts.serve_playground` | `scripts.wasm.serve_playground` |

### Compatibility and dependency maintenance

- Release wheels add CPython 3.15 on every supported platform, so a release now
  ships 20 wheels, and `Requires-Python` widens to `>=3.11,<3.16`. Wheels for
  3.11 to 3.14 are built as before. Release inspection derives the accepted
  `Requires-Python` from the tested interpreter list, and a test keeps the
  release matrix, package metadata and CI interpreters in step with it.
- The Python sdist no longer includes `rust-toolchain.toml`, so pip source builds
  use the installed Rust (1.94 or newer) instead of switching to the repository's
  1.99.0 pin. The crate archive omits it too, because the sdist copies the core
  crate's package list; Rust dependents are unaffected. CI now builds the Python
  binding with Rust 1.94.0, and each release compiles a wheel from the sdist with
  it. A future minimum Rust increase is a minor release under the
  [compatibility policy](docs/compatibility.md).

## 0.10.0 - 2026-12-11

Public Rust and Python API signatures, policy defaults, readings and supported
platforms are unchanged. Package and build identity becomes `0.10.0`,
including `normalizer-tr/0.10.0`. Normalized text is unchanged, so cached audio
and golden outputs from 0.9.0 remain valid.

### Added

- A typed ESM npm package, `normalizer-tr`, ships one prebuilt WASM binary for
  browsers, module workers and Node.js 22.12 or newer, with the same three
  policies, diagnostics and original UTF-8 ranges as the Rust core. It is
  released with the same version as the crate and the Python package. See the
  [WASM binding guide](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md).
- A browser playground at <https://erdemtuna.dev/normalizer-tr/> runs the same
  engine locally in a module worker and compares all three policies.

## 0.9.0 - 2026-12-10

Public API signatures, policy defaults and supported platforms are unchanged.
Package and build identity becomes `0.9.0`, including `normalizer-tr/0.9.0`.
Normalized text changes for the inputs listed below, so consumers that cache
audio or keep golden or snapshot outputs should regenerate them.

### Behavior changes

- An accepted independent following Digits hint no longer vetoes compact
  division: `3/4 /12` with hint `[4,7)` now reads `üç bölü dört bir iki`
  under all policies, complete with no issues or fallbacks. Previously
  Preserve left `3/4` unresolved, Reject failed, and Fallback read it
  literally with an InvalidExpression diagnostic. The hint retains `[4,7)`;
  the preceding pair now emits primary division components. Unhinted slash
  chains, invalid hints and unrelated source ownership are unchanged.
- The reviewed quantity forms `ücretiniz`, `bedeliniz` and `sayınız` override
  a preceding identifier cue: `Kimlik ücretiniz 250000`, `Dosya bedeliniz 250000`
  and `Referans sayınız 250000` now read `iki yüz elli bin` instead of individual
  digits. Preserve, Reject and Fallback share the primary Cardinal reading
  with unchanged original-source ranges and empty issue/fallback records.
  This is a finite contextual lookup change, not general noun inflection;
  explicit identifier fields and quantity-owner boundaries are unchanged.
- A claimed source owner no longer vetoes the compact division that follows
  it, so the attached and the spaced address field read the same pair:
  `adres: No: 12/4 3/4` now reads `... daire numarası dört üç bölü dört`
  where it returned `InvalidExpression` over `[16,19)` in Preserve and Reject.
  An accepted Digits hint behaves the same way (`/12 3/4`). An unresolved
  numeric fragment still joins the chain, so `1/ 3/4` is unchanged.
- Read a bare degree sign after a number as the unit `derece`: `90°` ->
  `doksan derece`, `30°'dir` -> `otuz derecedir`. These were unresolved and
  Fallback read `derece işareti`. `°C` is unchanged, other degree labels
  stay unresolved, and a degree sign without a number is not a unit.
  The label also reads before a spaced number: `° 25` ->
  `yirmi beş derece`.
- Add the unit label `°F`, read `derece Fahrenhayt`: `68 °F` ->
  `altmış sekiz derece Fahrenhayt`. It was a recognized unsupported label.
- Address neighborhood and avenue aliases read with their possessive form:
  `Atatürk Mah.` -> `Atatürk mahallesi` and `Bağdat Cd.` -> `Bağdat caddesi`
  (previously `mahalle` and `cadde`). Street aliases keep `sokak`, written-out
  `Mahalle` / `Cadde` prose is unchanged, and no other address reading moves.
  This changes successful normalized text for affected addresses; no public API
  change is involved.
- A closed list of 75 reviewed noun spellings licenses the ordinal reading after
  a dotted number: `3. taksiti` -> `üçüncü taksiti`, `12. katında` -> `on ikinci
  katında`, `2. kez` -> `ikinci kez`, `1. sırada` -> `birinci sırada`,
  `3. kattaki` -> `üçüncü kattaki`, `2. sıradaki` -> `ikinci sıradaki`,
  `50. madde` -> `ellinci madde`. `20. kat` moves from `yirmi. kat` to
  `yirminci kat` for the same reason. The list is closed, so `Toplam 25.
  ifadesi`, `2026. yıl`, `12. yılında` and `3. kalem` are unchanged, and an
  unlisted apostrophe tail such as `3. kat'xyz` is not a cue.
- A reviewed ordinal cue keeps its intent when it carries a case ending, and
  the same bounded context now licenses an Arabic number: `XX. yüzyılda` and
  `20. yüzyılda` read `yirminci yüzyılda`, `XXI. yüzyılın` reads
  `yirmi birinci yüzyılın`, and `II. Dünya Savaşı'nda` reads
  `ikinci Dünya Savaşı'nda`. The accepted cue forms are the six `yüzyıl` case
  forms and `savaşı` with `''`, `'nda`, `'ndan`, `'na`, `'nı`, `'nın`.
  `20. yüzyıl` changes from `yirmi. yüzyıl` to `yirminci yüzyıl`; uncued
  contexts such as `Toplam 25. ifadesi` are unchanged. Cue
  matching applies Turkish casing to the base word and the suffix, so
  `II. DÜNYA SAVAŞI'NDA` and `20. YÜZYILDA` resolve without the source text
  being rewritten, and an unfinished apostrophe (`II. Dünya Savaşı'`) is not
  a suffix, so it no longer establishes ordinal intent.
- `ms` is an approved unit label: `45 ms` -> `kırk beş milisaniye` and
  `45 ms'ye` -> `kırk beş milisaniyeye`. It is no longer reported through the
  unsupported-unit surface, so both policies resolve it.
- A single `-lik` derivation is admitted on approved quantity and currency
  readings: `5 kg'lık` -> `beş kilogramlık`, `3 GB'lık` -> `üç gigabaytlık`,
  `100 TL'lik` -> `yüz Türk liralık`, `100,50 TL'lik` ->
  `yüz Türk lirası elli kuruşluk`. The written suffix is validated against the
  label reading and rendered on the spoken head. Multi-word readings (`°C`,
  `kWh`, rates such as `km/sa`) and longer chains such as `5 kg'lıklar` stay
  unsupported, and Fallback
  no longer returns the earlier literal `kesme lık` tail for these sources.
- A plain count takes the same single derivation: `10'luk` -> `onluk`,
  `25'lik` -> `yirmi beşlik`, `100'lük` -> `yüzlük` (previously
  `on kesme luk`). Only an unsigned whole number qualifies, so `-5'lik`,
  `1,5'luk`, `10'luklar` and `40'ıncılık` stay failed owners.
- A money amount may write the minor unit after a dot: `2450.75 TL` reads
  `iki bin dört yüz elli Türk lirası yetmiş beş kuruş`, and `1.5 TL` reads
  `bir Türk lirası elli kuruş` (one digit names tens). Three digits stay
  grouping (`1.250 TL`), valid thousands groups such as `12.345.678 TL` are
  unchanged, and malformed multiple-dot minor notation such as `1.250.75 TL`
  is not an amount. A dot without a currency label is unchanged: Preserve
  reports unresolved work, Reject errors, and Fallback reads `bir nokta beş
  litre`.
- A clock keeps the written zero in its minute: `09:05` reads `dokuz sıfır beş`
  and `09:05'te` reads `dokuz sıfır beşte`. `16:30` is unchanged.
- A clock range uses `ile` before `arası`, `arasında`, `arasındaki`, `aralığı`
  or `aralığında`, with one of the closed intervening words `saat`, `saatleri`,
  `saatlerinde` or `saatlerine` in between: `09:00-13:00 arası` reads `dokuz
  ile on üç arası` and `09:00–17:30 saatleri arasında` reads `dokuz ile on yedi
  otuz saatleri arasında`. Without one of those words the connector stays
  `ila`.
- A reviewed identifier cue reads a four-to-32-digit code or three-to-eight
  written groups one digit at a time: `PIN 1234` reads `bir iki üç dört`,
  `Kod 12345` reads `bir iki üç dört beş`, and `Başvuru numaranız 20261114`
  reads `iki sıfır iki altı bir bir bir dört`; a colon on the cue does not
  block it (`Kod: 1234`, `PIN: 1234`). Generic words such as `kart`,
  `müşteri` and `ürün` do not establish identifier intent; a bare account or
  invoice noun is not a cue either, so `Hesabınıza 1234 yatırıldı.`,
  `Fatura tutarınız 250000` and `Hesap bakiyeniz 250000` keep amount readings.
  The generic domain nouns `başvuru`, `poliçe`, `abone`, `takip` and `posta`
  work the same way: they support an explicit field
  (`Başvuru numaranız 20261114`) but do not certify a code, so
  `Poliçe 20261114` stays a cardinal and `Başvuru ücretiniz 250000`,
  `Poliçe priminiz 250000`, `Başvuru sayınız 250000` and
  `Abone bedeliniz 250000` keep the amount reading.
  A quantity owner wins (`Kart 250000 TL`, `Ürün 123456 kg'ye`), including
  unsupported unit surfaces and compounds (`Kod 123456 oz`, `Kod 123456 / 7`),
  and the grouped path checks its terminal group the same way
  (`Kod 7340 1129 58 oz` keeps `58 oz` over `[14,19)`). Space grouping of one
  amount stays a value (`1 234 567`), and an uncued telephone shape keeps its
  number reading (`532 123 45 67`). A terminal period stays outside the Digits
  claim and ends both single and grouped codes, so `PIN 1234. 42` and
  `Kod 7340 1129 58. 42` keep the identifier and leave the period as
  punctuation. Leading zeroes are primary in explicit identifier context:
  `Müşteri numaranız 004512` now resolves under Preserve and Reject and the
  former issue/fallback records disappear.
- Read one compact `N/D` of plain nonnegative integers as `N bölü D`:
  `1/4` -> `bir bölü dört`. The slash was unresolved and Fallback named it.
  The reader does not evaluate the division and does not reorder it as a
  fraction. A suffix belongs to the divisor: `3/4'ten` -> `üç bölü dörtten`.
  Date, address and rate slashes are unchanged. Leading zeroes, signs,
  decimals, labels, spaced slashes and longer chains stay unresolved. An
  incomplete numeric fragment on either side keeps the pair unresolved
  (`1/ 3/4`, `/ 3/4`), two adjacent slash pairs with only whitespace form one
  chain (`1/2 3/4`, `1/2'ye 3/4`, `1/2 3/4'ten`), while punctuation starts an
  independent expression and a protected `/AB12` does not veto a neighbouring
  division in either direction. A date keeps temporal ownership instead of
  acting as a slash fragment, so `2026/12/31 3/4` reads both.

### Performance and known limits

The following-hint division change
([#87](https://github.com/erdemtuna/normalizer-tr/issues/87)) was measured on
the hosted paired
[performance workflow](https://github.com/erdemtuna/normalizer-tr/actions/runs/48533391751).
Some equivalent workloads were slower in all three repetitions: 512-byte
`unnamed-family` Reject by about 1.10-1.13x p95 and 4096-byte `address-fields`
Preserve by about 1.07-1.09x p95. Long malformed 32 KiB inputs and zero- or
256-hint inputs stayed around 0.99-1.01x median p95, with no growing rescan
signal in those inputs. No performance-neutrality or latency guarantee is claimed.

### Development tooling and maintenance

- Replace the yanked optional Serde 1.0.229 pin with 1.0.230 and align its
  core/derive lock entries, restoring fresh consumer dependency resolution.
  The feature remains optional; public APIs and normalization behavior are
  unchanged. Compare locked historical/head Serde API snapshots in CI while
  separately requiring fresh head-consumer resolution.
- Update the development-only serde_json pin to 1.0.157 for
  RUSTSEC-2026-0649 / RUSTSEC-2026-0650 and the transitive rustix lock entry
  to 1.1.6 for RUSTSEC-2026-0486. rustix is reached through proptest's
  tempfile dependency. Neither crate is a core or Python-binding runtime
  dependency; public APIs and normalization behavior are unchanged.
- Constrain the Python development/build tools' transitive filelock dependency
  to 4.3.0 to address the reported advisories. It is used by
  pip-audit through CacheControl's file cache, not by the installed normalizer.

## 0.8.2 - 2026-11-24

Public API signatures, policy defaults and supported platforms are unchanged.
Package and build identity becomes `0.8.2`, including `normalizer-tr/0.8.2`.

### Behavior changes

- Keep a single sentence period after a standalone zero-padded digit string or
  a recognized national or `+90` telephone number as punctuation. For `0042.`,
  Preserve and Reject report `[0,4)`, and Fallback returns `sıfır sıfır dört iki.`
  with a `leading_zeroes` diagnostic over `[0,4)`. To retain the period with an
  explicit Digits hint, select only the digits; an existing period-inclusive
  Digits hint still consumes it. Telephone hints should end before the period.

### Development tooling and maintenance

- Update regex to 1.13.2 and align the packaged license assets and notices with
  the locked regex, regex-automata and regex-syntax versions.
- Update Ruff to 0.17.6, pip-tools to 7.7.0 and importlib-metadata to 10.2.0
  in the Python development lock.
- Refresh the Python development/build tools and update the locked msgpack
  dependency to 1.2.3 to address CVE-2026-114613. This affects tooling only;
  the installed normalizer still has no Python runtime dependencies.
- Move the installed-binding macOS CI job to the supported macOS 15 runner,
  matching release builds without changing wheel platform requirements.
- Isolate the verification-only registry job's Rust toolchain from runner-image
  state, including the components required by the repository toolchain file.

## 0.8.1 - 2026-10-27

### Compatibility and dependency maintenance

Maintenance changes since 0.8.0. Registry availability is verified separately
from versioned source and build artifacts.

- Update the Rust core's Unicode-normalization dependency to 0.1.26 and the
  Python companion's PyO3 dependency to 0.30.1. Use PyO3's default extraction
  policy instead of its deprecated `skip_from_py_object` option; retain shared
  cancellation state and result records across all three policies.
- Public signatures, serialized labels, policy defaults and supported platforms
  are unchanged. No intentional reading, diagnostic or source-range migration
  is introduced. Package/build identity becomes `0.8.1`, including
  `normalizer-tr/0.8.1` in normalization results.
- Preserve Rust 1.94 minimum and ordinary CPython 3.11-3.14 support on the
  existing Windows/Linux x64 and macOS x64/arm64 wheel platforms. No audio,
  binding-latency improvement or universal performance guarantee is claimed.

### Development tooling and maintenance

- Enforce LF checkouts for property-test replay seeds so Windows and Linux
  produce matching core archives without changing the recorded counterexamples.
- Refresh locked development dependencies, including proptest 1.12.0 and
  serde_json 1.0.154, and clear the reported Python tool-environment advisories
  with reviewed dependency updates. These audit findings concern development
  and build tooling, not an established normalizer runtime vulnerability.
- Add opt-in bounded waiting for just-published PyPI metadata without retrying
  integrity failures, artifact downloads, consumers or publication. Ordinary
  registry verification remains fail-fast.
- Add a verification-only release dispatch for retained artifacts and fresh
  registry consumers, without building or publishing packages.
- Align current native dependency notices and wheel license assets with the
  reviewed crate versions, including Unicode-normalization's Unicode-3.0 notice.
  Guard asset versions and matching root/wheel notices in release helper tests.

## 0.8.0 - 2026-10-15

### Behavior and migration

Changes since 0.7.0. Registry availability is verified separately from versioned
source and build artifacts.

- Keep unsupported suffixed telephone runs atomic under Preserve, Reject and
  Fallback, including established malformed/incomplete runs and invalid
  separators. `0532 123 45 67'den` now has one invalid owner over `[0,18)`,
  instead of a successful suffixed Cardinal escaping its shortened owner.
  Fallback spells the whole owner literally with one Identifier/InvalidForm
  diagnostic. Valid unsuffixed telephone pronunciation and neighboring fields
  remain unchanged; telephone suffixes and invalid separators are not accepted.
  Migration: update text/segment/diagnostic snapshots and original byte ranges.
  Previously accepted component hints such as `Hint(0,11,"digits")` and
  `Hint(12,18,"cardinal")` now fail with `invalid_hint`, as required by whole-owner
  validation. Public types, serialized labels, policy defaults and limits are
  unchanged. No audio validation was performed.
  Mixed hyphen groups, adjoining phone parentheses and non-composing tail
  marks also retain one owner; phone-local closers do not escape as raw text,
  and outer prose wrappers remain independent.
  Marked closing-parenthesis graphemes no longer swallow the following token
  or cause an extended claim to skip it. Adjacent identifiers/quantities/names
  retain their own owners; standalone `)\u030112` now retains the closer and
  reads the independent number. Marked semicolon/comma compounds are unchanged.
  Repeated/empty tails after owned closers stay atomic and cannot quote away
  the suffix of a later independent phone.
  Empty-tail numeric compounds preserve confirmed outer parentheses without
  stripping unmatched invalid local closers; pairing is indexed lazily per call.

Supported standalone uppercase letters now receive primary Turkish letter names.
This applies to ordinary capitals and unmarked initials, not just technical
phrases. Default Preserve does not disable these primary readings.

| Input / policy | Previously | Now |
|---|---|---|
| `P ve S dalgaları`, every policy | Unchanged prose | `pe ve se dalgaları` |
| `C vitamini`, Preserve | Unchanged, incomplete, with an issue | Primary `ce vitamini`, complete without issues |
| `C vitamini`, Reject | Unresolved error | Primary `ce vitamini` |
| `C vitamini`, Fallback | `ce vitamini` with a Roman literal-fallback record | Same text, but primary Symbol / `letter.name`, without fallback records |
| `S Yılmaz`, every policy | Initial unchanged | `se Yılmaz` |

Public call shapes, fields, enum labels, hints, defaults and limits are unchanged,
but reading and diagnostic semantics change. Consumers must not assume that
Symbol excludes letters, or that a formerly literal Roman reading still appears
in `fallbacks`. Even A/O receive primary Symbol segments rather than Verbatim
provenance. Long singleton runs can now reach existing candidate/result budgets.
Lowercase, unknown uppercase words, arbitrary punctuation fragments and protected
compound owners are not newly spelled. Multi-letter Romans, contextual numeral
readings and valid explicit hints retain precedence. See
[standalone-letter boundaries](docs/normalization.md#standalone-uppercase-letters).

Isolated paired quotes now also support interior edge whitespace and unambiguous
nesting, while preserving wrappers and original UTF-8 ranges. This corrects more
than letter readings: `' SGK'ya'` becomes `' se ge kaya'`, and `' 25 TL'` becomes
`' yirmi beş Türk lirası'`, rather than leaving their contents unresolved or
speaking a closing quote as `kesme` under Fallback. Truly invalid contents remain
atomic, but diagnostic ranges/categories and literal output can change when the
wrapper is excluded. In `' 01 V'`, the quantity remains invalid at `[2,6)`.
Review stored source ranges as well as output text. See
[quote boundaries](docs/normalization.md#quotation-and-list-boundaries).

These changes concern normalized text and public result semantics; no
speech-model or audio-quality improvement is claimed.

### Performance and known limits

The phone-ownership fix includes an explicitly accepted measured cost on
equivalent malformed 4-32 KiB name-suffix workloads. The
[accepted risk and source-specific evidence](https://github.com/erdemtuna/normalizer-tr/pull/40#issuecomment-6176623522)
retain the absolute latency deltas and failed-work distinctions. Those
measurements are not a comparison of every 0.7.0/0.8.0 workload or a universal
latency, hard-deadline, peak-memory or no-regression guarantee.

### Development tooling and maintenance

- Separate telephone source ownership from IBAN coordination and compound
  scanning from the common token/index pass. Group telephone acceptance tests
  by their contract purpose; inputs, reading/policy behavior and public APIs
  are unchanged by this extraction.
- Separate serial performance orchestration, validated comparisons and Markdown
  presentation into focused modules. Register the extracted modules for
  latest-push performance evidence selection.
- Separate generic quote framing from raw atom admission with typed quote kinds.
  This refactor preserves the behavior described above.
- Validate native comparison reports against their respective source fixture
  catalogs, allowing append-only regression coverage without misvalidating
  an older baseline against newer inputs. Changed cohorts remain non-comparable.
- Include long-input and failed work in performance comparisons, with exact
  input/options, full outcomes and explicit non-comparability. Native and
  installed-Python reports require version two; regenerate older artifacts
  instead of adapting them. Public library APIs, behavior and limits are unchanged.
- Record the requested and measured baseline revisions explicitly. For the
  known version-two instrumentation transition, hosted PR comparisons use the
  frozen instrumented reference and run the complete measurements; other PRs
  use their actual base. Public compatibility still checks the actual PR base.
  See [PERFORMANCE.md](PERFORMANCE.md#hosted-pr-evidence) for the policy and usage.
- Exclude Python bytecode caches from the core package's explicit source list,
  so importing benchmark helpers does not break clean-source packaging.
- Label successful and failed long-input work in checked comparisons and stream
  native report serialization through a checked buffered writer. Frozen call
  timing boundaries and full evidence remain unchanged.
- Clarify fallback diagnostic strategies and make the measurement guide focus
  on running and interpreting comparisons. General README navigation follows
  main; release-specific references are explicitly labeled.

## 0.7.0 - 2026-10-11

- Add bounded plural, six-person possession, case, locative-plus-ki and copular
  suffixes for recognized numbers, percentages and quantities. Preserve
  established case readings and report conflicting new spoken analyses rather
  than selecting by parser iteration order.
- Support all date formats' case/copular tails with distinct written/spoken
  ending metadata, automatic year-first slash dates, exact following date cues,
  suffixed dotted clocks and validated dot/colon clock ranges.
- Read flat multiplication chains without evaluating them. Validate whole
  operands, retaining grouped money and excluding protected identifiers.
- Recognize contextual address aliases and atomic fields, numbered streets,
  postal digits/labels and locality separators.
- Correct grouped-account punctuation and continuation ownership, including
  component-hint and invalid-prefix escapes.
- Bound product lookahead at independent address fields, reject mixed arithmetic
  as one expression and exclude complete protected telephone operands.
- Keep grouped numeric ranges and date-plus-dash prose out of clock-range
  admission without weakening invalid clock validation.
- Remove pre-existing quadratic failed-telephone lookahead and electronic
  parenthesis trimming. Preserve policy outcomes and add cooperative checks
  during electronic boundary scanning.

### Migration

Public call shapes, enum variants, serialized labels and record fields remain
unchanged. New primary readings change text, strict-mode success and diagnostic
counts. Composite primary readings can emit multiple existing semantic segments;
whole-owner hints still cannot select their components. Each emitted component
counts toward work/output limits.

Rates deliberately change from `saatte doksan kilometre` to
`doksan kilometre saat` (and the analogous `m/s` order), for bare and suffixed
forms. Date suffixes validate against the last written component and are adapted
to the canonical spoken year. Clock ranges retain endpoint order; they do not
calculate an overnight duration. Address-specific postal labels and separator
readings apply only in reviewed address context.

Corrected source ownership can invalidate formerly admitted component hints and
change fallback spans. Invalid accounts still do not receive Iban certification.
Preserve/Reject/Fallback defaults and real input/control/limit errors remain.
No downstream speech-model validation was performed; this release validates
the library's normalized text, not audio quality.

## 0.6.0 - 2026-10-11

- Support plural, all six possessive forms and a final case suffix for every
  exact approved foreign name. `iPhone'umdan` reads `ayfonumdan`, and
  `iPhone'larımıza` reads `ayfonlarımıza`. See the
  [grammar and examples](docs/normalization.md#nominal-suffixes).
- Replace Instagram's `instıgrem` reading with `instagram` and the
  WhatsApp/Whatsapp reading `vats ep` with `vatsap`. `Instagram'a`,
  `Instagram'da` and `WhatsApp'tan` receive primary readings under every policy.
  There is no older pronunciation option or legacy suffix alias.
- Validate the pronunciation catalog once during initialization. Reject
  inconsistent definitions before normalization. Suffix matching uses borrowed
  fragments without allocating candidate outputs.
- Add name suffix regression cases and scaling workloads to the shared
  measurements. The original benchmark corpora and report keys are unchanged.

### Migration

Public signatures, enum values, serialized labels, record fields, hint kinds,
policy defaults, limits and dependencies are unchanged. The new grammar applies
only to exact approved names, not numbers, quantities, units or initialisms.
Existing casing, phrase ownership, source ranges and protected contexts remain
unchanged.

Bare Instagram and WhatsApp outputs change. Newly accepted suffixes no longer
produce unresolved issues or fallback diagnostics, and Reject can succeed.
Spellings based on the old readings, such as `Instagram'e`, `Instagram'de` and
`WhatsApp'ten`, no longer validate: Preserve retains the whole source with an
issue, Reject errors, and Fallback spells it literally. Update text snapshots
and code that depends on diagnostics. Malformed suffixes are not repaired.

Independent EMA Lightning listening validation was not performed; the release
owner waived that gate. Passing text tests and benchmarks does not establish
audio quality.

## 0.5.0 - 2026-10-09

- Remove repeated numeric-prefix scans from [comma-boundary detection](https://github.com/erdemtuna/normalizer-tr/pull/2#discussion_r4227273249) and literal
  fallback. Retain valid later numeric readings and cooperative control checks.
- Keep [duplicate currency markers](https://github.com/erdemtuna/normalizer-tr/pull/2#discussion_r4227273255) in one invalid prefixed amount rather
  than accepting separate money fragments.
- Evaluate [semicolon members](https://github.com/erdemtuna/normalizer-tr/pull/2#discussion_r4227273258) independently and validate complete
  [tight comma groups](https://github.com/erdemtuna/normalizer-tr/pull/2#discussion_r4228033170) before primary abbreviation/name admission. Keep ordinary
  spaced prose and genuine protected-source diagnostics unchanged.
- Add 65 reviewed uppercase initialisms (80 approved abbreviation spellings in
  total, including existing aliases) with typed pronunciation tails. `SGK`
  defaults to `se ge ka`; approved suffixes select `ke`/`ka` alternatives and
  PDF's `fe`/`ef` alternative without silently canonicalizing the reading.
  API/IP/HDMI use an explicit international `i` reading.
- Recognize guarded no-space abbreviation lists and trailing colon/period
  punctuation while protecting unknown prose, identifiers, electronic text and
  canonical Roman intent.
- Recognize compact quantities, supported spaced currency symbols, validated
  space-grouped money, additional percent positions and spaced contextual ranges.
  Validation remains exact; whole-span ownership is the intended contract.
- Add numeric-context `°C` (`derece Santigrat`), `V`, `kW`, `kWh` and `GB` with
  validated case suffixes, plus explicit capitalization aliases for doctor,
  professor and doçent titles.
- Support fixed `DD/MM/YYYY` with a date cue or whole Date hint. Bare/invalid
  slash notation remains literal under Fallback; clock seconds remain unsupported.
- Preserve smart double quotes, clearly paired single quotes and unambiguous
  quantity-list punctuation without confusing decimals or suffix apostrophes.
  Unknown uppercase prose such as `ABC` stays verbatim in every policy;
  protected identifiers and recognized Roman-looking notation keep their rules.
- Add 35 reviewed foreign-name speech aliases with 47 exact keys, including
  `Claude`, `ChatGPT`, `GitHub Copilot` and `Visual Studio Code`. They are primary
  readings under every policy, with explicit case aliases, bounded phrases and
  validated Turkish case suffixes; unknown spellings are not guessed.
  `EMA Lightning`, `ema lightning` and `ema-lightning` read as `ema laytning`.
- Add `SegmentKind::Pronunciation`, `FallbackClass::Pronunciation`, Python
  `"pronunciation"` labels and primary rule ID `pronunciation.name`.
- Reorganize internal modules by responsibility without changing public import
  paths or existing enum/Serde tags. Keep thematic lexical definitions in logical
  order with shared compile-time static indexes for borrowed lookup.
- Expand the ordered policy-contract catalog to 179 cases; the earlier 170 remain
  an exact prefix. Rust tests/benchmarks share its loader, and Python
  tests/measurements/verification cover every catalog input. Keep these
  measurements separate from the original frozen benchmark corpora and aggregates.

The [full-PR review](https://github.com/erdemtuna/normalizer-tr/pull/2#pullrequestreview-5466509996)
and [pronunciation review](https://github.com/erdemtuna/normalizer-tr/pull/2#pullrequestreview-5467492566)
of [`76eb8b4`](https://github.com/erdemtuna/normalizer-tr/commit/76eb8b454cb3b8079df8df94270f76497963fd71)
identified the scanning and ownership bugs above. The fixes restore the intended
contract; [regression tests](tests/review_regressions.rs) cover all three policies.

### Migration

Core, private Rust/Python companion and Python distribution versions are 0.5.0.
Public signatures, result/diagnostic fields, options, policy defaults, limits
and dependency pins are unchanged. The new enum variants were
appended without reordering existing values. Adding variants to these exhaustive
public enums is a **source-breaking change for existing exhaustive Rust matches**,
which must handle `SegmentKind::Pronunciation` and `FallbackClass::Pronunciation`.
Closed serialized schemas/allowlists must also accept `"Pronunciation"`.
Python segment kinds and fallback attempted classes use `"pronunciation"`. See
[diagnostics and serialization](docs/fallback.md#diagnostics-and-serialization).

The expanded recognition is a deliberate behavior
change: previously unresolved forms may resolve, Reject may succeed, and
fallback counts/readings may change. Fragment hints inside recognized compounds
are invalid. Compact strings matching an approved quantity are treated as
quantities, not opaque codes. Review output snapshots, diagnostic-dependent logic
and hint ranges. Approved initialisms previously left verbatim now receive
primary Abbreviation segments. Their unmatched suffixes produce structured
issues (or Reject errors) instead of being accepted as ordinary prose.
Exact approved foreign names now receive primary Pronunciation segments even
without context: `Apple` and `Rust` are aliases, while lowercase `apple` and
`rust` remain prose. Recognized names with wrong suffixes retain a whole-span
issue under Preserve, fail under Reject, or receive literal Fallback rather than
a repaired alias. Review casing-sensitive snapshots and segment-kind consumers.
No spelling override, global casing/whitespace rewrite, rounding or currency
conversion is added. See the [normalization reference](docs/normalization.md)
for exact boundaries. Speech aliases are Turkish-readable text, not phonemes or
evidence of speech-model quality.

## 0.4.0 - 2026-10-03

Opt into source faithful fallback with Python's `ambiguity_policy="fallback"`
or Rust's `AmbiguityPolicy::Fallback`. Existing valid readings and hints keep
precedence. Preserve remains the default, and Preserve/Reject behavior is unchanged.

Fallback handles ambiguous formats, identifiers and otherwise unhandled symbols.
It returns `complete=true` with separate `fallbacks` diagnostics and a derived
`fallback_used` getter/property. Invalid dates or accounts are read as written,
not repaired or certified. Input/hint errors, cancellation and resource limits
remain real errors.

Rust adds fallback enum variants and diagnostic types. Optional Serde results
now include `fallbacks` and `fallback_used`. Python exposes frozen diagnostic
records; its `fallback_used` property is not a stored dataclass field.
Update exhaustive Rust matches and strict serialized schemas as needed.
See the [fallback contract](docs/fallback.md).

## 0.3.0

First registry release of the shared Rust engine and typed Python binding.
Both distributions are named `normalizer-tr`, imported as `normalizer_tr`.
