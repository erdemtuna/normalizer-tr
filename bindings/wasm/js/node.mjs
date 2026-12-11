import { readFile } from "node:fs/promises";
import { initializeNormalizer } from "./runtime.mjs";

export { sourceRangeMapper } from "./runtime.mjs";

function loadSource(source) {
  if (source === undefined) {
    return readFile(new URL("./generated/normalizer_tr_bg.wasm", import.meta.url));
  }
  const url = typeof source === "string" && /^file:/i.test(source) ? new URL(source) : source;
  return url instanceof URL && url.protocol === "file:" ? readFile(url) : source;
}

export function createNormalizer(moduleOrPath) {
  return initializeNormalizer(moduleOrPath, loadSource);
}
