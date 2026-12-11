import { initializeNormalizer } from "./runtime.mjs";

export { sourceRangeMapper } from "./runtime.mjs";

export function createNormalizer(moduleOrPath) {
  return initializeNormalizer(moduleOrPath);
}
