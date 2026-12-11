import init, { preflight_limits, WasmNormalizer } from "./generated/normalizer_tr.js";

let initialization;
const tooManyHints = Symbol();

function utf8Width(scalar) {
  const cp = scalar.codePointAt(0);
  return cp <= 0x7f ? 1 : cp <= 0x7ff ? 2 : cp <= 0xffff ? 3 : 4;
}

function exceedsByteLimit(input, limit) {
  let bytes = 0;
  for (const scalar of input) {
    bytes += utf8Width(scalar);
    if (bytes > limit) return true;
  }
  return false;
}

function invalidOptions(message = "Options must serialize to JSON.") {
  return { status: "error", code: "InvalidOptions", message };
}

export async function initializeNormalizer(moduleOrPath, defaultSource) {
  let limits;
  if (initialization === undefined) {
    initialization = Promise.resolve()
      .then(() => moduleOrPath === undefined ? defaultSource?.() : moduleOrPath)
      .then((source) => init({ module_or_path: source }))
      .then(() => JSON.parse(preflight_limits()))
      .catch((error) => {
        initialization = undefined;
        throw error;
      });
    limits = await initialization;
  } else {
    [limits] = await Promise.all([initialization, moduleOrPath]);
  }
  const normalizer = new WasmNormalizer();
  return {
    normalize(input, options = {}) {
      if (typeof input === "string" && input.length > limits.input.max) {
        return { ...limits.input.outcome };
      }
      if (typeof input !== "string" || !input.isWellFormed()) {
        return {
          status: "error",
          code: "InvalidInput",
          message: "Input must be a well-formed Unicode string.",
        };
      }
      if (exceedsByteLimit(input, limits.input.max)) return { ...limits.input.outcome };

      let root;
      let optionsJson;
      try {
        optionsJson = JSON.stringify(options, function (key, value) {
          if (root === undefined) root = value;
          // Check the serialized root's hints before stringify visits any entries.
          else if (this === root && key === "hints" && Array.isArray(value) && value.length > limits.hints.max) {
            throw tooManyHints;
          }
          return value;
        });
      } catch (error) {
        return error === tooManyHints ? { ...limits.hints.outcome } : invalidOptions();
      }
      if (typeof optionsJson !== "string") return invalidOptions();
      if (optionsJson.length > limits.options_json_chars) {
        return invalidOptions("Options JSON exceeds the size limit.");
      }
      return JSON.parse(normalizer.normalize(input, optionsJson));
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
    bytes += utf8Width(scalar);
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
