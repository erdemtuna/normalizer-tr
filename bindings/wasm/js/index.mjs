import init, { WasmNormalizer } from "./generated/normalizer_tr.js";

let initialization;

export async function createNormalizer(moduleOrPath) {
  initialization ??= init({ module_or_path: moduleOrPath }).catch((error) => {
    initialization = undefined;
    throw error;
  });
  await initialization;
  const normalizer = new WasmNormalizer();
  return {
    normalize(input, options = {}) {
      if (typeof input !== "string" || !input.isWellFormed()) {
        return {
          status: "error",
          code: "InvalidInput",
          message: "Input must be a well-formed Unicode string.",
        };
      }
      return JSON.parse(normalizer.normalize(input, JSON.stringify(options)));
    },
    free() {
      normalizer.free();
    },
  };
}

export function sourceRangeMapper(input) {
  if (!input.isWellFormed()) {
    throw new TypeError("Input must be a well-formed Unicode string.");
  }
  const offsets = new Map([[0, 0]]);
  let bytes = 0;
  let units = 0;
  for (const scalar of input) {
    const cp = scalar.codePointAt(0);
    bytes += cp <= 0x7f ? 1 : cp <= 0x7ff ? 2 : cp <= 0xffff ? 3 : 4;
    units += scalar.length;
    offsets.set(bytes, units);
  }
  return ({ start, end }) => {
    const from = offsets.get(start);
    const to = offsets.get(end);
    if (from === undefined || to === undefined || from > to) {
      throw new RangeError("Expected an ordered UTF-8 range on scalar boundaries.");
    }
    return { start: from, end: to };
  };
}
