# Browser WASM binding

Private workspace member for local, client-side use. This crate is not
published to crates.io or npm. It uses the same Rust engine and Serde result
records as native callers; no network service or language rules live here.

## Build and check

From the repository root, use the toolchain in `rust-toolchain.toml`, Node 22 LTS
or later, and Python 3.13 (standard library only for this check):

```powershell
rustup target add wasm32-unknown-unknown
cargo install wasm-bindgen-cli --version 0.2.130 --locked
python -m scripts.check_wasm
```

`--chrome <path-to-chrome>` also tests the same web artifact in a Chromium
module worker. The fixture's Content Security Policy restricts script and
worker loads and connections to the fixture origin. The test checks the
fixture's asset requests and verifies that a worker fetch to a second loopback
origin is blocked. `--wasm-bindgen <path>` selects an existing CLI binary.
The check builds with the `wasm-release` profile (size optimization and LTO),
compares the full policy fixture catalog with native, and reports raw and
gzip-9 assets. The three runtime files (JS entry, generated JS and WASM) must
total at most 512 KiB compressed separately. The check uses temporary bundle
files and does not publish or deploy them. When updating wasm-bindgen, update
the crate pin, workspace lock, CLI version and archive checksum in CI together.

To keep a browser-test bundle, generate the same web output:

```powershell
cargo build --locked -p normalizer-tr-wasm --target wasm32-unknown-unknown --profile wasm-release
wasm-bindgen .\target\wasm32-unknown-unknown\wasm-release\normalizer_tr_wasm.wasm --target web --out-dir .\target\wasm-bundle\generated --out-name normalizer_tr --remove-name-section --remove-producers-section
Copy-Item .\bindings\wasm\js\index.mjs, .\bindings\wasm\js\index.d.mts .\target\wasm-bundle
```

Serve `index.mjs` and `generated/` as static assets (`.wasm` uses
`application/wasm`). `index.d.mts` defines the typed JS API.

## Use in a module worker

```js
import { createNormalizer, sourceRangeMapper } from "./index.mjs";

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

// Use the original submitted string to convert any returned range for JS slicing.
const toUtf16 = sourceRangeMapper("🧪 1.234");
const range = toUtf16({ start: 5, end: 10 }); // { start: 3, end: 8 }
```

The first `createNormalizer()` call starts module-wide initialization with the
colocated WASM asset or the supplied initialization input. Later calls reuse
that module; if a later call supplies a promise, its resolved value is ignored
but a rejection rejects that call. A failed initialization can be retried.
Reuse the normalizer across requests, and call `free()` when done if keeping
the module alive.

`normalize(input, options?)` defaults to Preserve. Each outcome is either
`{ status: "ok", result }` or `{ status: "error", code, message, ... }`.
Reject returns `Unresolved` with `issues`, never a partial result. Fallback
keeps its separate diagnostics; engineering errors such as `LimitExceeded`
are not treated as fallback results. The `LimitExceeded(Result)` boundary can
differ from 64-bit native builds because the result budget charges each record's
size on the target. Caller hints have `start`, `end` and
`kind`. Hint and result coordinates are still half-open offsets into the
original UTF-8 bytes. `sourceRangeMapper` converts only scalar-aligned
boundaries to UTF-16 indices, with no text normalization; malformed UTF-16 is
rejected rather than silently replaced.

Calls are synchronous in the worker. Use request IDs to discard stale
responses, and terminate the worker if a hard timeout is necessary. Native
`std::time::Instant` deadlines are not supported on this WASM target. This
binding does not expose a timeout or accept a cancellation signal.
A thrown error from `normalize()` (such as a WASM trap) is fatal for that
instance: terminate and recreate the worker rather than retrying on it.
