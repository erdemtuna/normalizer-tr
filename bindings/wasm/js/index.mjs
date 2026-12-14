import { initializeNormalizer } from "./runtime.mjs";

export { sourceRangeMapper } from "./runtime.mjs";

/** @type {typeof import("./index.d.mts").createNormalizer} */
export function createNormalizer(moduleOrPath) {
  return initializeNormalizer(moduleOrPath);
}
