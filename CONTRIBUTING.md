# Contributing

Use minimal synthetic examples when reporting bugs: written input, expected
spoken text, actual completeness/issues, options/hints, revision and environment.
Do not include credentials, real account identifiers or private customer text.

## Set up

The release toolchain is Rust 1.99.0. The declared minimum is 1.94: CI tests the
core, builds the Python binding and checks the WASM binding with 1.94.0, and each
release compiles a wheel from the published sdist with it. `rust-toolchain.toml`
pins repository and release builds only; the sdist omits it, so pip source
builds use the consumer's Rust, and the crate omits it with the shared package
list. The toolchain file includes rustfmt/Clippy.
Python release tests cover ordinary CPython 3.11–3.15 on the selected
Windows/Linux/macOS platforms. On Windows, install the MSVC C++ build tools.

```powershell
git clone https://github.com/erdemtuna/normalizer-tr.git
Set-Location normalizer-tr
cargo test --locked
```

For Python development, install a [uv](https://docs.astral.sh/uv/) release within
the `required-version` range in the root `pyproject.toml`, then:

```powershell
uv sync --locked
uv pip install --reinstall .\bindings\python
.\.venv\Scripts\python.exe -m pytest .\bindings\python\tests -q
```

`uv sync --locked` creates `.venv` with every development tool group from the
hashed, cross-platform `uv.lock` and fails if the lock is stale. A later exact sync
removes the separately installed binding, so reinstall it after syncing.

Core/binding development needs no Torch, model files or credentials.

For the browser and Node.js binding, see
[WASM development](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md).
Its hand-written JavaScript, TypeScript and CSS use the pinned Biome and
TypeScript versions from the root `package.json`; run `npm ci` once, then
`npm run lint` (or `npm run format` to apply fixes).
The binding crate remains private; npm packages are released separately.

## Code layout

| Module | Responsibility |
|---|---|
| `src/api` | Public contract behind crate-root re-exports |
| `src/classify/scan` | Tokenization, punctuation, quote framing and lookahead indexes |
| `src/classify/readers` | Ordered dispatch, explicit hints, precedence and whole-expression claims |
| `src/classify/addresses` | Address context, vocabulary, field validation and atomic emission |
| `src/domain` | Validated numeric, quantity, temporal, electronic and identifier values |
| `src/domain/quantities.rs` and `src/domain/quantities/` | Quantity parsing and realization, percentage grammar and numeric ranges |
| `src/domain/composite.rs`, `src/domain/address.rs` | Typed, nonrecursive constituents and address meanings |
| `src/domain/lexicon` | Approved abbreviation/name catalogs and shared compile-time lookup indexes; typed spoken tails remain in the domain |
| `src/notation` | Shared written-form helpers, explicit character names and noncertifying source surfaces |
| `src/interpretation.rs` | Neutral findings retaining their family, original issue and prevalidated alternatives |
| `src/resolution` | Static policy selection; `fallback` renders alternatives, ordered literals and code-point strategies with bounded emission |
| `src/morphology` | Name inflection (`nominal`) and bounded numeric, quantity and date suffixes (`tails`) |
| `src/numerals.rs`, `src/verbalize.rs` | Exact rendering, including operators and address parts |
| `src/source_map.rs` | NFC recognition mapped to original UTF-8/grapheme coordinates |
| `src/resources.rs` | Immutable patterns validated and cached once, not input/result memoization |
| `src/pipeline.rs` | Source composition and work limits; `ResultBuilder` accounts for segments, diagnostics and adjacency padding, then aggregates Reject after engineering checks |

Classification/domain code does not depend on the renderer. Source date/time
surfaces do not relax validated domain constructors. Borrowed literal parts
share exact numeric and approved-label helpers; the fallback emitter checks
controls and capacity during traversal. `src/classify/symbols.rs` supplements
only unclaimed graphemes in Fallback. Python and WASM expose this engine without
duplicating language rules.

### Reader and domain boundaries

- Process IBANs before telephone candidates. Keep telephone intent and source
  ownership separate from strict value validation. Telephone and range readers
  share `lexicon::range_noun`, not their full label rules.
- Only an immediately following **accepted** Digits hint can release a blocked
  compact division. A hint request alone does not establish a boundary.
- Ordinary quantities and product operands share `Quantity::parse_prefixed`.
  Validate a flat product before emitting any operand. Store ranges rather than
  copied text for verbatim constituents.
- Keep numeric parentheses atomic in `scan/compounds.rs`; certify external
  wrappers lazily. Token construction and indexing belong in `scan/mod.rs`.
- Match name suffixes against the current stem. Keep numeric suffix analysis
  and realization on shared terminal transitions; borrow the matched text.

`src/domain/lexicon/abbreviations.rs` is the abbreviation catalog entry point.
It owns default and alternate Lexemes with typed source/target tails. The parent
lexicon validates suffixes and selects a reading; scanners use approved bases
only for source boundaries. Keep new names out of scanner, rendering and Python
special cases. Definitions live in thematic `titles`, `civic`, `education`,
`finance` and `technology` modules; maintain them in logical order, not alphabetical
order. `src/domain/lexicon/static_index.rs` combines the groups at compile time
for allocation-free binary lookup.
Test global key uniqueness, index coverage and unambiguous variant suffixes.

`src/domain/lexicon/pronunciations.rs` owns the exact foreign-name catalog,
grouped into `ai`, `developer` and `consumer`. It shares the static-index helper;
bounded phrase candidates are borrowed from that index. Keep approved spellings,
text aliases and typed suffix tails together. `src/classify/readers/pronunciation.rs`
claims the longest exact phrase after whole electronic recognition, without
guessing casing or meanings. Test all approved case families, invalid suffix
ownership, mixed prose, protected identifiers, phrase boundaries and original
Unicode coordinates. Text goldens are not speech-model/audio validation.

The scanner indexes numeric/phone-run ends and prefix digit counts once for
bounded lookahead and
distinguishes paired quotation boundaries from suffix apostrophes. Keep
recognition separate from strict value validation and share typed label metadata.
Its incremental piece signals and complete tight-list admission stay separate
from domain parsing and rendering. Rejecting a group must not invent candidates
or hide genuine unresolved findings; source admission belongs with boundary claims.
Queued independent address fields bound reader lookahead. Do not discard stale
owners to recover from a conflicting claim. Electronic trimming counts
parentheses once and updates the count while trimming, with cooperative checks.

Shared quote framing constructs one certified transparency map and merges its
offsets with retained legacy boundaries. Tokenization uses the sorted boundary
membership view; standalone admission uses the same certificate. The merged
offsets are not matched opening/closing pairs. A consumer that needs pairing
must preserve separate authoritative frame information rather than infer pairs
from adjacent union entries.

## Change rules and tests

State the purpose and acceptance examples before expanding coverage: positive
readings, forms that must remain rejected, and important mixed contexts.
Keep tightly coupled implementation/tests together; separate unrelated refactors
from behavior changes rather than impose a PR line-count limit. For large changes,
use independent review when available, not a mandatory second-person approval.

CI checks public Rust compatibility against the PR base and freezes Python
call defaults/records and Serde labels in tests. The public behavior artifact
shows before/after outcomes from the same shared fixture inputs and all three
policies. It is review evidence, not another expectation catalog: intentional
changes still require reviewed goldens and migration notes. Classify each change
with the [compatibility policy](docs/compatibility.md). When an outcome changes
in anything but issue explanation text, the job fails unless the PR also changes
the Unreleased `### Behavior changes` section of the changelog; the failure lists
the changed inputs and policies. A new fixture input whose outcome is the same at
the base does not trigger it, and neither does an input that panicked or returned
an internal error at the base and no longer does: list that patch-level fix
under another heading, such as `### Fixes`. Any head panic fails the job. The Rust API
check is patch-level unless the core version's 0.x minor increases, as in the
breaking PR that bumps `0.10.0` to `0.11.0`; that PR is then checked as a
breaking release (`scripts/ci/semver.py`). Every other PR, including later ones
in the same release cycle, must stay patch-compatible. The PR that bumps to
`1.0.0`, and every later PR, stays patch-level until a post-1.0 policy is
decided. Release preflight checks the changelog's `### Breaking changes`
section separately, because that section also covers Python, JavaScript,
default and limit changes the Rust check cannot see.

Public result and error enums are `#[non_exhaustive]`, so bindings match them
with a wildcard and the compiler no longer lists what a new variant must update.
When adding a variant, update the core label (`labels!` or
`NormalizeError::code()` and `every_error()`), the label manifest
`tests/fixtures/labels.json`, the Python aliases in
`bindings/python/python/normalizer_tr/_labels.py`, the WASM `Failure` code,
`bindings/wasm/js/index.d.mts`, the label sets in
`scripts/performance/outcomes.py`, and the code lists in the binding READMEs
and `docs/normalization.md`. Tests tie the manifest to the core and every
listed copy to the manifest, except the README and docs lists and which error
codes measurements admit. Add a fixture or test that produces the variant
through each binding that can report it. A new `HintKind` also needs the Python hint parser
(`bindings/python/src/lib.rs`), the facade's `HintKind` literal and the
longest-label assumption in the WASM options-size bound.

Add positive, negative and mixed-sentence tests. Assert completeness, issue
scope and byte ranges as well as text. Preserve matched-invalid compounds
instead of rewriting their fragments. Reuse exact-number/morphology helpers;
do not introduce unsafe Rust, floating-point money, global lowercasing,
emitted-text reparsing or result caches. Review deliberate reading changes
separately from refactors; do not regenerate fixtures just to pass.
Fallback must not change successful primary readings or Preserve/Reject
outcomes, silently drop symbols, certify invalid dates/accounts, or mask
controls/limit errors as preservation. Add its handled reasons to `fallbacks`,
not unresolved `issues`; assert that completion, provenance and source
partitions agree. See [the fallback contract](docs/fallback.md).

`tests/fixtures/policy-contract.json` is an ordered catalog of logical groups
under `tests/fixtures/policy-contract/`. Rust tests and benchmarks share a
compiled fixture loader; installed-Python tests and verification consume the
same catalog. Add cross-feature cases and exercise Preserve, Reject and Fallback
independently. Do not alter the frozen benchmark inputs/order to improve an aggregate.
Append new groups and retain existing case IDs and order. Change expected
outputs only for intentional behavior changes documented in the changelog.

`tests/telephone_ownership.rs` is one integration target with focused ownership,
neighbor, hint, punctuation and scaling modules under `tests/telephone_ownership/`.
Its support assertions add complete provenance/rule/source-partition checks
beyond the shared whole-case loader. Installed phone regressions live in
`bindings/python/tests/test_telephone_ownership.py`; shared inputs remain in
the append-only policy catalog, not in a second expectation schema.

An intentionally open source delimiter can use `"composable": false` to opt out
of the concatenation property, not its individual all-policy tests or benchmarks.
Keep deterministic whole-source interaction regressions for such cases; joining
isolated goldens with a semicolon does not itself isolate quote context.

Whole-source validation is separate from constituent primary emission.
Components retain original grapheme-safe ranges and must partition their owner.
Inserted spoken labels attach to an existing nonempty component; altered text
is not Verbatim. Every semantic constituent counts as work and every output
record is charged to the logical result budget. Malformed product owners remain
atomic; address failures are atomic at the field, not the whole address.
`tests/support/policy_contract.rs` supplies the Rust loader; Python consumers
flatten the files in catalog order and fingerprint every input. The report key
`expanded_coverage_measurement` is retained for compatibility, not a second
fixture suite. Fixture origins and rights are recorded in
[data provenance](src/data/provenance.md).

Name matching and rendering share typed suffix transitions. Reuse them rather
than deriving harmony from English spelling or duplicating rules in readers
or Python. Initialization checks the catalog once and returns
`InvalidConfiguration` for inconsistent definitions. Different grammatical
analyses can have the same spoken result; tests should accept that agreement
and reject conflicting outputs.

## Checks

```powershell
cargo fmt --all --check
cargo clippy --locked --workspace --all-targets --all-features -- -D warnings
cargo test --locked --all-features
cargo doc --locked --no-deps --all-features
.\.venv\Scripts\python.exe -m ruff check bindings\python benches scripts
.\.venv\Scripts\python.exe -m ruff format --check bindings\python benches scripts
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m mypy.stubtest normalizer_tr._native
.\.venv\Scripts\python.exe -m unittest discover -s scripts\tests -t .
.\.venv\Scripts\python.exe -m scripts.ci.checks pins
```

Rebuild/reinstall the binding after native/facade changes before running its
tests or `stubtest`, which compares the shipped `.pyi` stubs with the compiled
module. CI also checks default/no-default Rust configurations and installed-wheel
tests, without models.

The default Rust API check uses the PR base directly. The all-feature check
compares locked base/head JSON snapshots with the pinned checker's own rustdoc
flags, so a historical yanked dependency cannot prevent the comparison.
Feature selection happens during both snapshot builds; file-input comparisons
do not accept feature flags. A separate fresh Serde consumer must still resolve
and build the head without borrowing its lockfile.

`scripts` is a stdlib-only development package, not part of the installed
library. Run its CLI modules from the repository root with
`python -m scripts.<area>.<tool>`. Shared paths/report IO and fixture loading live in
`scripts/common.py`; tooling tests live in `scripts/tests/`, standalone Rust
probes/consumers in `scripts/rust/`, and the standalone installed-wheel consumer
in `scripts/python/`. Registry verification reads both consumers from archived
release tags, so keep their paths and the wheel consumer's stdlib-only imports.
`scripts/verify.ps1` remains the full local verification entry point.

Tests mirror the tooling packages. Run one area with, for example,
`python -m unittest discover -s scripts/tests/release -t .`. For older
automation, see the [module migration table](CHANGELOG.md#python-typing-and-development-tooling).

For native and installed-Python reports, follow the
[comparison procedure](PERFORMANCE.md#run-a-comparison). In `scripts/performance/`,
`baseline.py` selects the trusted PR or release baseline, `compare.py`
orchestrates builds and serial runs, `comparison.py` compares
validated evidence, and `summary.py` renders Markdown without invoking builds
or samplers. Native workload registration lives
in `benches/latency.rs` and `benches/latency/support.rs`. Disjoint workload
modules expose ordinary private `cases()`/`check()` functions; the ordered
`workload_inventory.json` declares coverage metadata, not duplicated goldens.
Keep preparation, independent checks and serialization outside call timers.
Follow the [installed-wheel procedure](PERFORMANCE.md#python-and-measurement-limits)
before sampling. Compile-only checks and untimed tests do not establish gains.

`tests/reader_interactions.rs` generates combinations around the reviewed
clock/range, arithmetic/address and electronic-boundary failures. It uses the
existing proptest framework, not a separate fuzz toolchain. Reproduce and expand
a recorded failure with standard controls:

```powershell
$env:PROPTEST_CASES = '2048'
$env:PROPTEST_RNG_SEED = '12345'
cargo test --locked --test reader_interactions
Remove-Item Env:PROPTEST_CASES, Env:PROPTEST_RNG_SEED
```

Retain minimized failures as shared Rust/Python regressions. Track useful
evidence through ordinary issues/PRs: regressions found after release, review
rework and CI feedback duration, not lines changed or PR counts.

## Dependency maintenance

Dependabot proposes related Cargo, Python-tool and Actions updates. Python tools
are exact direct pins in the root `pyproject.toml` dependency groups (`build`,
`test`, `lint`, `typecheck`, `release`, `audit`; `dev` includes them all). The
committed `uv.lock` resolves them once for every supported platform and Python
version and records hashes. After editing a pin, relock and check:

```powershell
uv lock
uv sync --locked
.\.venv\Scripts\python.exe -m scripts.ci.checks pins
```

Do not hand-edit `uv.lock` or upgrade unrelated packages incidentally (`uv lock`
keeps existing versions unless asked to upgrade). Transitive security floors belong
in `[tool.uv] constraint-dependencies`. Each workflow job syncs only the groups it
needs with `uv sync --locked`, which installs the exact locked closure.
Workflows install the floor of `required-version` (`resolution-strategy: lowest`)
with checksums bundled in the pinned `astral-sh/setup-uv`, so CI exercises the same uv
that Dependabot's uv updater uses. Keep the whole range compatible with that bundled
uv (its job log prints the version): raise the floor only after Dependabot ships it,
and widen the ceiling before Dependabot moves to a new minor, or Dependabot reports
`tool_version_not_supported`.

Workflows and `scripts/verify.ps1` consume these pins rather than maintain their
own versions. The isolated-build maturin pin in `bindings/python/pyproject.toml`
must still match; `python -m scripts.ci.checks pins` checks that invariant and
rejects duplicated installer, action or uv version pins and retired lock files.
Dependabot's uv updater does not edit that build manifest, so its separate maturin
PR fails `pins` until the same PR updates `bindings/python/pyproject.toml`; this
keeps wheels, sdists and the development environment on one reviewed maturin. No write-enabled PR repair workflow or automatic merge
policy is used. Native updates can still require maintainer reconciliation if
upstream platform requirements change.

For native dependency updates, align the current root/wheel notices and versioned
wheel license assets with the exact upstream crates. Preserve license bytes and
label historical inventories as snapshots. Release helper tests reject stale
asset versions and mismatched notice copies.

The root `pyproject.toml` holds the Ruff, mypy and pytest policy. Ruff selects
explicit rule families, so a Ruff version update does not implicitly add or
remove rules. mypy runs in strict mode over the binding, its tests, scripts and
benchmarks; pytest runs in strict mode and treats warnings as errors. Suppressions
name a specific code and give a reason.

RustSec and every package in the universal `uv.lock` (all platforms and Python
versions, not only the auditing runner's) are audited on dependency/workflow PRs, scheduled maintenance and release builds. Network/tool
failures are failures, not clean audits. Core/binding consumers still require
no Python runtime dependency. There is no automatic dependency merge.

### WASM tooling and Pages

Update the `wasm-bindgen` crate pin, `Cargo.lock`, and the CLI version and
archive checksum in [the install action](https://github.com/erdemtuna/normalizer-tr/blob/main/.github/actions/install-wasm-bindgen/action.yml)
together. Match the local CLI command in the
[WASM checks](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md#verify-locally)
to that version.

The [Pages workflow](https://github.com/erdemtuna/normalizer-tr/blob/main/.github/workflows/pages.yml)
publishes the [playground](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md#playground)
from `main`. For initial setup, choose **Settings → Pages → Build and
deployment → Source → GitHub Actions**.

`scripts/wasm/build_playground` also writes the agent index `llms.txt` and the
single-file `llms-full.txt` from the documents listed in `scripts/wasm/llms.py`;
add a new user-facing guide there. `context7.json` limits
Context7 indexing to user documentation; keep its exclusions in step with new
source or tooling folders.

## CI scope

Pushes to `main` and manual runs execute every CI job. A PR skips a job only
when every path changed since the PR base matches a narrow scope in
`scripts/ci/scope.py` that excludes that job: presentation files (`assets/`,
`SECURITY.md`, issue and PR templates) run no job, browser playground and test
files and the root JavaScript tooling configuration run only the browser job,
and Python development environment changes (root `pyproject.toml`, `uv.lock`) run
only the Windows and installed-binding jobs. Any other path, including README, docs and
the changelog, runs everything. `CI gate` accepts a skipped job only when the
successful scope job deselected it. Performance evidence instead considers the
latest push.

Add a scope only after confirming that no other job reads its paths, and test
it in `scripts/tests/ci/test_scope.py`. CodeQL runs on main, weekly and on PRs
that change more than Markdown, `assets/` or issue templates.

GitHub sometimes abandons a queued job when no hosted runner (usually macOS
arm64) acquires it: the job ends cancelled after about 15 minutes with no runner,
no steps and the annotation "The job was not acquired by Runner of type hosted".
The `CI retry` workflow (`.github/workflows/ci-retry.yml`, logic in
`scripts/ci/retry.py`) then reruns the failed jobs and the gate once. It does so
only for the first attempt of a failed run, only when every unsuccessful job
besides the gate was abandoned, and only when no newer run shares the run's
concurrency group (the same branch and head repository, with PR runs kept apart
from push and manual runs). Real failures, concurrency and user cancellations,
and later attempts are never rerun; rerun those by hand. The listener's run
summary records each decision for every failed attempt. Like every
`workflow_run` workflow, it runs from `main`, so changes to it take effect only
after merge.

Workflow checkouts may read only the contexts classified in
`scripts/tests/ci/workflow_policy.py`, never dispatch inputs. Jobs that check out
PR-head or step-derived code may use only actions whose caching is classified
there, with caching off. Classify a new context, trigger or action there with its
trust argument instead of loosening the rule. Workflows with any other trigger
than `pull_request`, `push`, `schedule`, `workflow_dispatch` or `workflow_call`,
such as `workflow_run` or `pull_request_target`, must set top-level
`permissions: {}`, grant permissions per job and interpolate no expression into
a step's `run`, `shell` or inline script; values reach scripts only through `env`.

## Full verification

For full local package/consumer/audit/performance verification, provision:

```powershell
cargo install cargo-audit --version 0.22.2 --locked --root .\target\audit-tool
git clone https://github.com/RustSec/advisory-db.git .\target\advisory-db
```

From a clean committed checkout, use a new absolute output directory:

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$output = Join-Path $env:TEMP 'normalizer-tr-verification-01'
.\scripts\verify.ps1 -PythonPath $python -OutputDirectory $output
```

Optional `-RustupHome <absolute-isolated-path>` selects an existing isolated
toolchain. The sdist consumer stage builds with the `rust-toolchain.toml`
channel, because the sdist omits that file. Keep the output/environment path
short on Windows to avoid path-length limits. Outputs include logs, packages,
consumers and a checksum manifest.
See [PERFORMANCE.md](PERFORMANCE.md) for host-specific timing limits.

## Releasing

Maintain [CHANGELOG.md](CHANGELOG.md): leave changes under Unreleased until the
next version and release date are agreed. Before publishing, update core/binding
versions consistently and finalize that entry without rewriting past releases.
Choose the version level from the [compatibility policy](docs/compatibility.md).
Open the entry with whether normalized text and diagnostics changed, and keep
`### Breaking changes` and `### Behavior changes` first. Publishing preflight
rejects a version without a finalized entry, a patch release that lists either
section and, from 1.0, a non-major release with breaking changes.
Releases use stable `MAJOR.MINOR.PATCH` versions; npm and PyPI preflight reject
pre-release versions.
Mark preparation-only entries clearly, then finalize release wording before
tagging. Versioned source and build artifacts do not imply registry availability;
confirm each registry's publication independently.
Platform requirements are in the
[Python guide](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/python/README.md#install).

[release.yml](https://github.com/erdemtuna/normalizer-tr/blob/main/.github/workflows/release.yml)
is manually dispatched. Its default is build/test only: 20 wheels,
a tested source distribution (also compiled with the declared minimum Rust; that
wheel is not published), the core archive and
an exact checksum manifest. No PR or ordinary push publishes packages.

For verification-only recovery, set `verify_run` to the numeric run ID that
produced the original `verified-release` artifact and leave `publish=false`.
Only the read-only registry-verification job runs. Before downloading, it checks
that the run is this repository's `release.yml` dispatch of a stable
`v<version>` tag on that tag's commit, that it completed and that its artifact
inspection succeeded.
A run whose publication or post-publication check failed remains usable. It then
downloads that artifact by ID with a digest check, requires the manifest to name
the same run and commit, checks live bytes and exercises fresh PyPI/crates.io
consumers. The consumers come from that tag's commit, whose `Cargo.toml` version
must equal the tag and the manifest; the verifier itself comes from the
dispatched branch. Dispatch from `main` to verify any release whose artifact is
still retained, or from a fix branch for a verifier fix. It does not rebuild,
upload or rerun publication; `publish=true` with `verify_run` is rejected.
The retained report does not change the original run's conclusion.

PyPI publication requires a matching `v<version>` tag, `publish=true`, the `pypi`
environment and its configured Trusted Publisher. Only the publish job has OIDC
permission; no persistent PyPI token is stored.

Publishing preflight requires the tagged commit to be in `main` history and its
latest main-push CI run to have succeeded. A green run on another revision is
not release evidence. The `pypi` environment requests explicit owner approval
(self-approval is allowed) and permits release tags only. Build-only dispatch
does not require a release tag or upload anything.

Publish the core to crates.io using owner-configured Cargo authentication, from
the same clean revision and byte-identical reviewed archive. The internal
Rust/Python companion keeps `publish = false`. Verify fresh registry consumers
and live checksums afterward.

The publish job verifies every PyPI file against `release-manifest.json` and
exercises a fresh installed-wheel consumer. After owner-controlled crates.io
publication, check both registries from the release checkout with a downloaded
`verified-release` artifact and a new output directory. Without the
`--source-run`, `--source-head` and `--source-tag` provenance the recovery job
passes, the checkout supplies the consumers and must be at the release version:

```powershell
python -m scripts.release.artifacts registry <verified-directory> --registry pypi --registry crates --output <new-output-directory>
```

Ordinary verification is fail-fast. The immediate post-publication step opts in
to `--wait-for-publication`: it makes at most five PyPI metadata requests, waiting
five seconds between retryable attempts, with the existing request timeouts.
Only a missing release (HTTP 404) or missing expected files with correct hashes
can wait. Unexpected or duplicate files and any checksum mismatch fail immediately,
including corruption in an otherwise incomplete set. Other network failures are
not retried. Downloads and consumers run once after complete metadata admission.
The flag requires `--registry pypi` and never retries a package upload.

Each registry reports verified, not-published or failed independently. Missing
publication, checksum differences and failed consumers do not produce success.
Response-read timeouts retain a failed registry result and do not prevent other
requested checks; the final report still causes a nonzero outcome.
The verifier never uploads or retries publication.

After both registries are verified, review the README quickstarts and package
links. If an installation example pins a version, make sure it points to a
published release.

### npm (WASM)

The [npm release workflow](https://github.com/erdemtuna/normalizer-tr/blob/main/.github/workflows/release-npm.yml)
is manual and build-only by default. It packages the same version as the root Cargo manifest
and Python build; do not edit an independent npm version. It tests and retains
the `.tgz`, with a manifest on release tags. Branch builds cannot publish or
attest. Tagged runs require the matching stable `v<version>` tag, source in
`main` history and a green main-push CI run on that exact commit.

The first release, 0.10.0, was bootstrapped once with a short-lived token
because npm Trusted Publishing requires an existing package. Its tarball has
GitHub artifact provenance, not npm provenance. The token, its environment and
the one-time workflow were removed afterwards. Do not reintroduce CI publish
tokens; the `npm` GitHub environment keeps its release-tag rule and required
reviewer, `v*` tags are protected against creation by non-admins, updates
and deletion, and npm publishing access requires 2FA and disallows bypass
tokens.

Subsequent releases use npm Trusted Publishing for `erdemtuna/normalizer-tr`,
`release-npm.yml` and environment `npm`, allowing direct publication without
dist-tag management. npm deletes a new trusted publisher connection that is not
validated by a successful publish within two days, so check it on the
package's access settings right before each release and recreate it if it
is missing. Dispatch with `publish=true`, `bootstrap=false` on the
matching tag and approve the deployment. Publish one version at a time; the
workflow serializes publication across tags and requires the new version to
exceed npm's current `latest`. Only the publish job has npm OIDC access; it does
not rebuild or repack.

After publication, run `python -m scripts.wasm.package registry verified` to
compare registry metadata and downloaded bytes with the retained artifact.
Also perform a fresh exact-version install against
`https://registry.npmjs.org`, run `npm audit signatures --registry https://registry.npmjs.org`
in that consumer, and check npm's provenance points to the expected source
and workflow. If a publish result is unclear, inspect registry state before
retrying; never overwrite a release. A GitHub Release attachment is optional
and must reuse the exact verified `.tgz`, not a rebuild.

Never paste credentials into chat, command arguments or source. If an upload has
an uncertain result, inspect the registry before retrying. Do not reuse a version
for different artifacts. Registry publishing is owner-controlled after
built-artifact verification, never an untrusted PR action.

Owned contributions are Apache-2.0; retain third-party notices. Keep credentials,
models, integrations, private history, audio, wheels, environments and reports
outside the public source/packages and Git.
