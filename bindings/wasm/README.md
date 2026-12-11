# Browser WASM binding

Run the same Rust normalizer in a browser worker. This is a private workspace
crate: no backend, crates.io package, or npm package.

## Verify locally

From the repo root, use the pinned Rust toolchain, Node 22 LTS or later, and
Python 3.13 (no extra Python packages).

```powershell
rustup target add wasm32-unknown-unknown
cargo install wasm-bindgen-cli --version 0.2.130 --locked
python -m scripts.check_wasm
```

- **Parity and size:** The check builds a temporary bundle, compares all policy
  fixtures with native, and caps the sum of gzip-9 asset sizes at 512 KiB.
- **Browser:** Add `--chrome <path>` to check the Chromium worker, verify its
  fixture asset requests, and confirm CSP blocks a fetch to a second origin.
- **CLI:** Use `--wasm-bindgen <path>` to select an existing binary.

<details>
<summary>Build a bundle to keep</summary>

```powershell
cargo build --locked -p normalizer-tr-wasm --target wasm32-unknown-unknown --profile wasm-release
wasm-bindgen .\target\wasm32-unknown-unknown\wasm-release\normalizer_tr_wasm.wasm --target web --out-dir .\target\wasm-bundle\generated --out-name normalizer_tr --remove-name-section --remove-producers-section
Copy-Item .\bindings\wasm\js\index.mjs, .\bindings\wasm\js\index.d.mts .\target\wasm-bundle
```

Serve `index.mjs` and `generated/` as static files (`.wasm`: `application/wasm`).
When updating wasm-bindgen, update the crate pin, lockfile, CI CLI version,
and archive checksum together.

</details>

## Worker example

```js
import { createNormalizer } from "./index.mjs";

const ready = createNormalizer();
self.onmessage = async ({ data: { id, input } }) => {
  const normalizer = await ready;
  self.postMessage({
    id,
    outcomes: ["Preserve", "Reject", "Fallback"].map((policy) =>
      normalizer.normalize(input, { policy }),
    ),
  });
};
```

## API essentials

- **Initialization:** The first `createNormalizer()` call chooses the WASM
  source. Later calls reuse it; a later loader promise can reject its own call
  but cannot replace the module. Failed initialization can be retried.
- **Results:** Preserve is the default. Check `status` before reading `result`.
  Reject returns `Unresolved` with `issues`, never partial output. Fallback does
  not hide resource errors. See the [TypeScript API](js/index.d.mts).
- **Offsets:** Hints and results use half-open UTF-8 byte ranges.
  `sourceRangeMapper(input)` converts scalar-aligned ranges to UTF-16 for JS
  slicing. Pass the original string; malformed UTF-16 is rejected.
- **Result limit:** `LimitExceeded(Result)` can differ from 64-bit native
  builds because the budget uses each target's record sizes.
- **Worker lifecycle:** Reuse the normalizer and call `free()` when done.
  Calls are synchronous, without built-in timeouts or cancellation. Use IDs to
  discard stale replies. On a hard timeout or a thrown `normalize()` error,
  terminate and recreate the worker; do not retry on the same instance.
