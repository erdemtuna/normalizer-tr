# normalizer-tr

[![CI](https://github.com/erdemtuna/normalizer-tr/actions/workflows/ci.yml/badge.svg)](https://github.com/erdemtuna/normalizer-tr/actions/workflows/ci.yml)
[![crates.io](https://img.shields.io/crates/v/normalizer-tr)](https://crates.io/crates/normalizer-tr)
[![crates.io total downloads](https://img.shields.io/crates/d/normalizer-tr?label=crates.io%20total%20downloads)](https://crates.io/crates/normalizer-tr)
[![PyPI](https://img.shields.io/pypi/v/normalizer-tr)](https://pypi.org/project/normalizer-tr/)
[![PyPI total downloads](https://static.pepy.tech/badge/normalizer-tr)](https://pepy.tech/projects/normalizer-tr)
[![npm](https://img.shields.io/npm/v/normalizer-tr)](https://www.npmjs.com/package/normalizer-tr)
[![Apache-2.0 license](https://img.shields.io/github/license/erdemtuna/normalizer-tr)](https://github.com/erdemtuna/normalizer-tr/blob/main/LICENSE)

Turkish text normalization for speech, with a Rust core and a typed Python API.
Convert numbers, money, dates, measurements and other supported notation into
spoken Turkish, with original-source ranges and structured diagnostics.
Runs offline, without a speech model or service. Decimal and money arithmetic
is exact.

[Try it in your browser](https://erdemtuna.dev/normalizer-tr/). Coding agents can
read [llms.txt](https://erdemtuna.dev/normalizer-tr/llms.txt).

[EMA Lightning](https://github.com/canberk7/ema-lightning) uses `normalizer-tr`
to prepare Turkish text before speech synthesis.

## At a glance

Examples use the default `preserve` policy unless noted.

<!-- readme-showcase: policy-contract fixture IDs in table order
compact-cents
slash-cued
time-dotted-suffix-intent
trailing-percent-suffix
compact-unit
spaced-range
identifier-leading-zero
phone-valid-national-unchanged
address-compound-no-apartment
initialism-sgk-default
name-ema-lightning-hyphenated
identifier
-->

| Family | Written | Spoken |
|---|---|---|
| Money | `25,50TL` | yirmi beş Türk lirası elli kuruş |
| Date | `tarih 03/04/2026` | tarih üç Nisan iki bin yirmi altı |
| Time | `14.30'da` | on dört otuzda |
| Percentage | `12,5%'lik` | yüzde on iki virgül beşlik |
| Measurement | `5kg` | beş kilogram |
| Range | `10 - 15 kişi` | on ila on beş kişi |
| Identifier digits | `Müşteri numaranız 004512` | Müşteri numaranız sıfır sıfır dört beş bir iki |
| Telephone | `0532 123 45 67` | sıfır beş yüz otuz iki yüz yirmi üç kırk beş altmış yedi |
| Address | `adres: No:12/4` | adres: bina numarası on iki, daire numarası dört |
| Approved initialism | `SGK` | se ge ka |
| [Approved foreign name](https://github.com/erdemtuna/normalizer-tr/blob/main/docs/normalization.md#approved-foreign-names) | `ema-lightning` | ema laytning |
| Fallback (opt-in) | `AB12` | a be bir iki |

## Python

```sh
python -m pip install normalizer-tr
```

```python
from normalizer_tr import Normalizer

normalizer = Normalizer()
result = normalizer.normalize("25 TL; 5 kg")
assert result.normalized_text == "yirmi beş Türk lirası; beş kilogram"
assert result.complete
```

Wheels support CPython 3.11 to 3.15 on Windows and Linux x64, and macOS
x64 and arm64. Compatible wheels need no Rust compiler.
[Platform requirements and source builds](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/python/README.md#install).

## Rust

Requires Rust 1.94 or newer. From your project directory:

```sh
cargo add normalizer-tr
```

```rust
use normalizer_tr::{NormalizeError, NormalizeOptions, Normalizer};

fn main() -> Result<(), NormalizeError> {
    let normalizer = Normalizer::new()?;
    let result = normalizer.normalize("25 TL; 5 kg", &NormalizeOptions::default())?;
    assert_eq!(result.normalized_text(), "yirmi beş Türk lirası; beş kilogram");
    assert!(result.complete());
    Ok(())
}
```

Reuse a `Normalizer` across calls. It is cloneable and `Send + Sync`.
Enable the optional `serde` feature to serialize results.

## JavaScript and TypeScript

Install the ESM package from npm:

```sh
npm install normalizer-tr
```

```js
import { createNormalizer } from "normalizer-tr";

const normalizer = await createNormalizer();
try {
  const outcome = normalizer.normalize("25 TL");
  if (outcome.status === "ok") console.log(outcome.result.normalized_text);
} finally {
  normalizer.free();
}
```

See the [WASM guide](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md)
for Node.js, browser bundlers and module workers.

## Choose how to handle ambiguity

| Policy | Behavior |
|---|---|
| `preserve` (default) | Keep unresolved spans as written. Return `complete=false` and `issues`. |
| `reject` | Return an error if any span is unresolved. |
| `fallback` | Render unresolved notation and symbols. Return handled assumptions in `fallbacks`. |

```python
result = normalizer.normalize("1.234; AB12", ambiguity_policy="fallback")
assert result.normalized_text == "bin iki yüz otuz dört; a be bir iki"
assert result.complete and not result.issues
assert result.fallback_used
```

In Rust, pass
`NormalizeOptions::default().with_ambiguity_policy(AmbiguityPolicy::Fallback)`
(or `AmbiguityPolicy::Reject`).

Fallback prefers clear formats, then literal readings and named symbols, then
spoken Unicode codes. It does not correct invalid facts or certify identifiers.
Check `fallbacks` when those assumptions matter. Invalid input or hints,
cancellation and resource limits remain errors in every policy.

Hints provide explicit intent. All hint and diagnostic ranges are original
UTF-8 byte offsets, not character positions.

## Documentation

| Guide | Contents |
|---|---|
| [Rust API (latest release)](https://docs.rs/normalizer-tr) | Published types, methods and examples |
| [Python API](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/python/README.md) | Hints, errors, cancellation and building |
| [Normalization reference](https://github.com/erdemtuna/normalizer-tr/blob/main/docs/normalization.md) | Supported formats and boundaries |
| [Fallback](https://github.com/erdemtuna/normalizer-tr/blob/main/docs/fallback.md) | Reading strategies and diagnostics |
| [Compatibility](https://github.com/erdemtuna/normalizer-tr/blob/main/docs/compatibility.md) | Release levels, readings and cache keys |
| [Contributing](https://github.com/erdemtuna/normalizer-tr/blob/main/CONTRIBUTING.md) | Repository setup, architecture and verification |
| [Performance](https://github.com/erdemtuna/normalizer-tr/blob/main/PERFORMANCE.md) | Running and interpreting development measurements |

This is a pre 1.0 library with bounded coverage, not a universal pronunciation
engine. Repository guides follow `main`; the Rust API link documents the latest
published crate. Patch releases keep readings and diagnostics unchanged. Minor
releases list changed inputs under *Behavior changes* and, before 1.0, API breaks
under *Breaking changes* in the
[changelog](https://github.com/erdemtuna/normalizer-tr/blob/main/CHANGELOG.md).

## License

[Apache-2.0](https://github.com/erdemtuna/normalizer-tr/blob/main/LICENSE),
with [third party notices](https://github.com/erdemtuna/normalizer-tr/blob/main/THIRD_PARTY_NOTICES.md).

Thanks to [@canberk7](https://github.com/canberk7) for his contribution to fallback support.
