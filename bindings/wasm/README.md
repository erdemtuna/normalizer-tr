# Browser WASM binding

Run the same Rust normalizer in a browser worker. This is a private workspace
crate: no backend, crates.io package, or npm package.

## Playground

The [playground](playground/) runs all three policies in one module worker. It
only displays Rust outcomes, with context in the source inspector; your text
stays in the browser. Example inputs are selected from the policy-contract
fixtures during the build.

From the repository root, after installing the tools below:

```powershell
python -m scripts.build_playground
python -m scripts.serve_playground
```

Open `http://127.0.0.1:8000/`. The local server sets JavaScript and WASM MIME
types explicitly, regardless of the Windows registry. For a rebuild, use
`--output` with a fresh directory or empty `target/playground` first. The
builder refuses a nonempty output so stale files cannot be included in the
site artifact. To test the built site (including project Pages subpath
routing) or capture review screenshots, run:

```powershell
node .\bindings\wasm\tests\playground-smoke.mjs .\target\playground "<Chrome path>"
```

Pass an optional third argument for the screenshot directory.

The Pages workflow publishes from `main`. If Pages is not configured, set
**Settings → Pages → Build and deployment → Source** to **GitHub Actions**.
The page's meta CSP covers the document; on a host that supports custom
headers, also send the CSP on the worker response to enforce it in the worker.

## Verify locally

From the repo root, use the pinned Rust toolchain, Node 22 LTS or later, and
Python 3.13 (no extra Python packages). `check_wasm` runs on Windows and Linux;
the bundle commands below use PowerShell.

```powershell
rustup target add wasm32-unknown-unknown
cargo install wasm-bindgen-cli --version 0.2.130 --locked
python -m scripts.check_wasm
```

- **Parity and size:** The check builds a temporary bundle, compares all policy
  fixtures with native, and caps the total gzip-9 size of the JS entry,
  generated JS, and WASM at 512 KiB. TypeScript declarations do not count.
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
When updating wasm-bindgen, update the crate pin, lockfile, and the CLI version
and archive checksum in `.github/actions/install-wasm-bindgen/action.yml`
together.

</details>

The browser needs module workers and `String.prototype.isWellFormed`; CI tests
only Chromium.

For a strict CSP, allow `script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'`.
WASM will not load without `'wasm-unsafe-eval'` under that policy.

## Worker example

```js
import { createNormalizer } from "./index.mjs";

let ready;
self.onmessage = async ({ data: { id, input } }) => {
  try {
    const normalizer = await (ready ??= createNormalizer());
    const outcomes = ["Preserve", "Reject", "Fallback"].map((policy) =>
      normalizer.normalize(input, { policy }),
    );
    self.postMessage({ id, outcomes });
  } catch {
    self.postMessage({ id, fatal: true }); // Main thread: recreate the worker.
  }
};
```

Convert byte ranges before slicing JavaScript strings:

```js
import { sourceRangeMapper } from "./index.mjs";

const source = "🧪 1.234";
const { start, end } = sourceRangeMapper(source)({ start: 5, end: 10 });
source.slice(start, end); // "1.234", at UTF-16 indices [3, 8)
```

Hint example: `normalizer.normalize("IV", { hints: [{ start: 0, end: 2, kind: "Roman" }] })` reads `dört`.
Hint kinds and result labels use Rust/Serde names such as `"Roman"` and `"Pronunciation"`, not Python’s lowercase labels.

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
- **Limits:** Input over 32 KiB UTF-8 or more than 256 hints returns
  `LimitExceeded`; oversized options JSON returns a short `InvalidOptions`
  (see the [limits table](../../docs/normalization.md#hints-coordinates-and-errors)).
  `LimitExceeded(Result)` can differ from 64-bit native builds because the
  budget uses each target's record sizes.
- **Worker lifecycle:** Reuse the normalizer and call `free()` when done.
  Calls are synchronous, without built-in timeouts or cancellation. Use IDs to
  discard stale replies. On a hard timeout or a thrown `normalize()` error,
  terminate and recreate the worker; do not retry on the same instance.
