import { createNormalizer, sourceRangeMapper } from "./index.mjs";

/** @import { AmbiguityPolicy, Normalizer, NormalizeOutcome, SourceRange, Utf16Range } from "./index.mjs" */
/** @import { Inspected, InspectedOutcome, NormalizeRequest, WorkerReply } from "./protocol.mjs" */

/** @type {AmbiguityPolicy[]} */
const policies = ["Preserve", "Reject", "Fallback"];
/** @type {Promise<Normalizer> | undefined} */
let ready;

/**
 * @param {NormalizeOutcome} outcome
 * @returns {{ range: SourceRange }[][]}
 */
function rangedRecords(outcome) {
  if (outcome.status === "ok") {
    const { segments, issues, fallbacks } = outcome.result;
    return [segments, issues, fallbacks];
  }
  return outcome.code === "Unresolved" ? [outcome.issues] : [];
}

self.onmessage = async (/** @type {MessageEvent<NormalizeRequest>} */ { data: { id, input } }) => {
  try {
    ready ??= createNormalizer();
    const normalizer = await ready;
    const outcomes = policies.map((policy) => normalizer.normalize(input, { policy }));
    /** @type {((range: SourceRange) => Utf16Range) | undefined} */
    let toUtf16;
    for (const outcome of outcomes) {
      for (const records of rangedRecords(outcome)) {
        for (const record of records) {
          toUtf16 ??= sourceRangeMapper(input);
          // This loop is what turns each record into its inspected form.
          /** @type {Inspected<typeof record>} */ (record).utf16 = toUtf16(record.range);
        }
      }
    }
    self.postMessage(/** @satisfies {WorkerReply} */ ({ id, outcomes: /** @type {InspectedOutcome[]} */ (outcomes) }));
  } catch (error) {
    console.error("Could not run the normalizer worker:", error);
    self.postMessage(/** @satisfies {WorkerReply} */ ({ id, fatal: true }));
  }
};
