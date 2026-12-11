import { readFile } from "node:fs/promises";
import { initializeNormalizer } from "./runtime.mjs";

export { sourceRangeMapper } from "./runtime.mjs";

function readWasm() {
  return readFile(new URL("./generated/normalizer_tr_bg.wasm", import.meta.url));
}

export function createNormalizer(moduleOrPath) {
  return initializeNormalizer(moduleOrPath, readWasm);
}
