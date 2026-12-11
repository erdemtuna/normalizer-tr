# normalizer-tr

Turkish text normalization for speech in browsers and Node.js. The package
ships the prebuilt Rust engine as WebAssembly; no native build or service is
needed. See the [JavaScript guide](https://github.com/erdemtuna/normalizer-tr/blob/main/bindings/wasm/README.md)
for supported runtimes, worker setup, and the typed API.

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

Hints and diagnostics use byte offsets into the original UTF-8 input.
Use `sourceRangeMapper` before slicing JavaScript strings.
