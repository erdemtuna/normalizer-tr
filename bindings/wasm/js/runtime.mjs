import init, { preflight_limits, WasmNormalizer } from "./generated/normalizer_tr.js";

/** @import { NormalizeOutcome, Normalizer, SourceRange, Utf16Range, WasmInput } from "./index.d.mts" */

/**
 * @typedef {object} PreflightLimit
 * @property {number} max
 * @property {NormalizeOutcome} outcome
 */

/**
 * Limits the WASM module reports so oversized requests never cross into it.
 * @typedef {object} PreflightLimits
 * @property {PreflightLimit} input
 * @property {PreflightLimit} hints
 * @property {number} options_json_chars
 */

/** @typedef {(source: WasmInput | undefined) => WasmInput | undefined | Promise<WasmInput | undefined>} SourceLoader */

/** @type {Promise<PreflightLimits> | undefined} */
let initialization;
const tooManyHints = Symbol();

/** @param {string} scalar */
function utf8Width(scalar) {
  // String iteration yields non-empty scalars, so the first code point always exists.
  const cp = /** @type {number} */ (scalar.codePointAt(0));
  return cp <= 0x7f ? 1 : cp <= 0x7ff ? 2 : cp <= 0xffff ? 3 : 4;
}

/**
 * @param {string} input
 * @param {number} limit
 */
function exceedsByteLimit(input, limit) {
  let bytes = 0;
  for (const scalar of input) {
    bytes += utf8Width(scalar);
    if (bytes > limit) return true;
  }
  return false;
}

/** @returns {NormalizeOutcome} */
function invalidOptions(message = "Options must serialize to JSON.") {
  return { status: "error", code: "InvalidOptions", message };
}

/**
 * @param {WasmInput | Promise<WasmInput> | undefined} moduleOrPath
 * @param {SourceLoader} [loadSource]
 * @returns {Promise<Normalizer>}
 */
export async function initializeNormalizer(moduleOrPath, loadSource = (source) => source) {
  let limits;
  if (initialization === undefined) {
    initialization = Promise.resolve(moduleOrPath)
      .then(loadSource)
      // wasm-bindgen falls back to the WASM file beside its glue module when no source is given.
      .then((source) => init(source === undefined ? undefined : { module_or_path: source }))
      .then(() => /** @type {PreflightLimits} */ (JSON.parse(preflight_limits())))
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

      /** @type {unknown} */
      let root;
      // JSON.stringify returns undefined for unserializable roots such as functions.
      /** @type {string | undefined} */
      let optionsJson;
      try {
        optionsJson = JSON.stringify(
          options,
          /**
           * @this {unknown}
           * @param {string} key
           * @param {unknown} value
           */
          function (key, value) {
            if (root === undefined) root = value;
            // Check the serialized root's hints before stringify visits any entries.
            else if (this === root && key === "hints" && Array.isArray(value) && value.length > limits.hints.max) {
              throw tooManyHints;
            }
            return value;
          },
        );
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

/**
 * @param {string} input
 * @returns {(range: SourceRange) => Utf16Range}
 */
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
