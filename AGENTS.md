# Working in normalizer-tr

- **Keep language rules in Rust.** Reuse typed lexicon and morphology helpers, not scanner, Python or WASM special cases. Check changes to accepted spellings and suffixes separately from changes to spoken text.
- **Test the installed binding.** Use one Python environment and rebuild/reinstall after native changes, even without a version bump.
- **Reproduce before claiming.** Verify the source revision and loaded native module; release notes are not proof of a fix, and text tests are not audio validation.
- **Protect source ownership.** Invalid compounds stay atomic. New readers must not steal protected identifiers, list members or adjacent address fields.
- **Check all three policies.** Assert text, completeness, diagnostics and original UTF-8 ranges; fallback must not hide cancellation or limit errors.
- **Measure scaling, not just warm p95.** Include malformed/long inputs; compare equivalent base/head workloads serially and preserve frozen benchmark inputs.

## Where to look

- Changing recognition or policy: [code layout](CONTRIBUTING.md#code-layout),
  [normalization](docs/normalization.md), [fallback](docs/fallback.md)
  and [test expectations](CONTRIBUTING.md#change-rules-and-tests).
- Verifying a change: [setup](CONTRIBUTING.md#set-up), [checks](CONTRIBUTING.md#checks)
  and [CI scope](CONTRIBUTING.md#ci-scope). Check which jobs actually ran.
- Checking distribution behavior: test the installed [Python wheel](PERFORMANCE.md#python-and-measurement-limits)
  or [npm tarball](bindings/wasm/README.md#test-the-installed-npm-package), not just the source tree.
- Optimizing: read the [comparison procedure](PERFORMANCE.md#run-a-comparison)
  and [previous experiments](PERFORMANCE.md#historical-investigations).
- Changing compatibility or publishing: see the [compatibility policy](docs/compatibility.md),
  [migration notes](CHANGELOG.md) and the [release procedure](CONTRIBUTING.md#releasing).
