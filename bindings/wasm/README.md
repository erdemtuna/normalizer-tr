# JavaScript WASM binding

Run the same Rust normalizer in Node.js or a browser, without a backend.
The Rust binding crate is private; the JavaScript package ships one prebuilt
WASM binary and its TypeScript declarations.

## Install

Install with `npm install normalizer-tr`.
In an ES module, `import { createNormalizer } from "normalizer-tr"` and call
`await createNormalizer()`. Node.js 22.12 or later loads the installed binary
from disk without a network request. CommonJS callers can use `import()`.
For an explicit local asset, pass a `file:` URL or URL string, for example
`createNormalizer(import.meta.resolve("normalizer-tr/wasm"))`.

In browser builds the default loader fetches the separate `.wasm` asset on
initialization. CI exercises Vite and webpack 5 production builds and Chromium
module workers (Vite: `worker: { format: "es" }`). Use a same-origin worker and
serve the asset as `application/wasm`. If your bundler does not emit URL assets (for example
bare Rollup), copy `normalizer-tr/wasm` as a static asset and pass its served
URL to `createNormalizer(url)`. Externalize the package
for Node-side SSR rather than bundling the browser loader on the server.

For static browser hosting without a bundler, keep `index.mjs`, `runtime.mjs`
and `generated/` together. Same-origin hosting is preferred. After publication,
jsDelivr (`https://cdn.jsdelivr.net/npm/normalizer-tr@VERSION/index.mjs`) and
UNPKG (`https://unpkg.com/normalizer-tr@VERSION/index.mjs`) can serve the same
layout; use an exact version and raw assets, not `latest` or transformed
endpoints. Cross-origin loads need CORS and CSP permission. SRI on the entry
script does not cover imported modules or the WASM fetch. For a known WASM
hash, pass `fetch(wasmUrl, { integrity: "sha384-…" })` on the first
initialization and obtain the hash from a trusted copy of the archive.

## Playground

The [playground](playground/) runs all three policies in one module worker and
links Rust outcomes to the original text in the source inspector. The build
selects examples from the policy-contract fixtures.

From the repository root, after installing the tools below:

```powershell
python -m scripts.wasm.build_playground
python -m scripts.wasm.serve_playground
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

For deployment, see [Pages setup](../../CONTRIBUTING.md#wasm-tooling-and-pages).
The page's meta CSP covers the document; on a host that supports custom
headers, also send the CSP on the worker response to enforce it in the worker.

## Verify locally

From the repo root, use the pinned Rust toolchain, Node 22.12 or later, and
Python 3.13 (no extra Python packages). `scripts.wasm.check` runs on Windows and Linux;
the bundle commands below use PowerShell.

```powershell
rustup target add wasm32-unknown-unknown
cargo install wasm-bindgen-cli --version 0.2.130 --locked
python -m scripts.wasm.check
```

- **Parity and size:** The check builds a temporary bundle, compares all policy
  fixtures with native, and caps the total gzip-9 size of browser runtime
  files at 512 KiB. TypeScript declarations and the Node loader do not count.
- **Browser:** Add `--chrome <path>` to check the Chromium worker, verify its
  fixture asset requests, and confirm CSP blocks a fetch to a second origin.
- **CLI:** Use `--wasm-bindgen <path>` to select an existing binary.

The browser needs module workers and `String.prototype.isWellFormed`; CI tests
only Chromium.

For a strict CSP, allow `script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'`.
WASM will not load without `'wasm-unsafe-eval'` under that policy.

### Test the installed npm package

The default check tests a temporary bundle. `--npm-output` also packs and
installs the tarball in a clean consumer project, then compares the installed
entry point with the bundle on every policy fixture:

```powershell
python -m scripts.wasm.check --npm-output target/wasm-npm
```

For packaging alone, use `python -m scripts.wasm.package pack` instead.
Both examples produce `target/wasm-npm/normalizer-tr-<version>.tgz`, which you
can unpack for static hosting. Use a fresh `--npm-output` or `pack --output`
directory for another build; neither command overwrites an archive.

To test an existing archive without rebuilding, run `npm install <path-to-tarball>`
in a clean project, copy [node-smoke.cjs](tests/npm/node-smoke.cjs) into that
project and run `node node-smoke.cjs` there to check exports and WASM loading.

For `wasm-bindgen` updates, see [WASM tooling](../../CONTRIBUTING.md#wasm-tooling-and-pages).

### Lint and type-check the JavaScript

The root `package.json` pins Biome and TypeScript for the hand-written binding,
playground and test sources; no package is published from it.

```powershell
npm ci
npm run lint       # Biome formatting, lint and import order; `npm run format` applies formatting
python -m scripts.wasm.check --bundle-output target/wasm-bundle
python -m scripts.wasm.build_playground
npm run typecheck  # strict checkJs against js/index.d.mts and the generated declarations
```

The type-check reads the wasm-bindgen declarations and playground examples from
those two build outputs, so empty `target/wasm-bundle` and `target/playground`
before rebuilding.

## Worker example

```js
import { createNormalizer } from "normalizer-tr";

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
import { sourceRangeMapper } from "normalizer-tr";

const source = "🧪 1.234";
const { start, end } = sourceRangeMapper(source)({ start: 5, end: 10 });
source.slice(start, end); // "1.234", at UTF-16 indices [3, 8)
```

Hint example: `normalizer.normalize("IV", { hints: [{ start: 0, end: 2, kind: "Roman" }] })` reads `dört`.
Hint kinds and result labels use Rust/Serde names such as `"Roman"` and `"Pronunciation"`, not Python’s lowercase labels.
The declarations export `SegmentKind`, `IssueCategory`, `FallbackClass`,
`FallbackReason`, `FallbackStrategy`, `ErrorCode` and `LimitKind`. The result
label aliases also accept any string; `ErrorCode` and `LimitKind` are closed per
release and can widen in a minor release.

## API essentials

- **Initialization:** The first `createNormalizer()` call chooses the WASM
  source. Later calls reuse it; a later loader promise can reject its own call
  but cannot replace the module. Retry is supported if loading or compiling
  fails before the generated bindings cache an instance. Use the WASM asset
  from the same package version as the JavaScript. If the bindings cache an
  incompatible instance, retrying in the same context cannot replace it;
  recreate the worker, reload the page, or restart the Node.js process.
- **Results:** Preserve is the default. Check `status` before reading `result`.
  Reject returns `Unresolved` with `issues`, never partial output. Fallback does
  not hide resource errors. See the [TypeScript API](js/index.d.mts). A minor
  release can add result fields; ignore unknown ones (see
  [output records](../../docs/compatibility.md#output-records)).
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

## Compatibility policy

The npm version tracks the Rust/Python release and follows the shared
[compatibility policy](../../docs/compatibility.md), which defines release levels
for API and reading changes. For this package, the public API is the root ESM API
and declarations, initialization, policy defaults, result and error variants,
labels, UTF-8 ranges and documented runtime requirements.
`normalizer-tr/wasm` is a static asset path, not a supported raw WASM ABI.
Match on `code`, `limit` and issue `category`, not on `message` or `explanation` text.

Labels are open sets: a minor release can add result labels (segment kinds,
issue categories, fallback classes, reasons and strategies), error codes and
limits. Error codes and limits are closed unions in each release's
declarations, so `never`-based exhaustiveness checks may need a new branch after
an upgrade; keep a default branch for unknown values.
