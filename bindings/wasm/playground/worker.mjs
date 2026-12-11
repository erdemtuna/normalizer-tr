import { createNormalizer, sourceRangeMapper } from "./index.mjs";

const policies = ["Preserve", "Reject", "Fallback"];
let ready;

self.onmessage = async ({ data: { id, input } }) => {
  try {
    const normalizer = await (ready ??= createNormalizer());
    const outcomes = policies.map((policy) => normalizer.normalize(input, { policy }));
    let toUtf16;
    for (const outcome of outcomes) {
      const { segments, issues, fallbacks } = outcome.status === "ok" ? outcome.result : outcome;
      for (const records of [segments, issues, fallbacks]) {
        for (const record of records ?? []) {
          record.utf16 = (toUtf16 ??= sourceRangeMapper(input))(record.range);
        }
      }
    }
    self.postMessage({ id, outcomes });
  } catch (error) {
    console.error("Could not run the normalizer worker:", error);
    self.postMessage({ id, fatal: true });
  }
};
