import { createNormalizer, sourceRangeMapper, type WasmInput } from "normalizer-tr";

const wasm: WasmInput = new Uint8Array();
const normalizer = await createNormalizer(wasm);
const original = "🧪 25 TL";
const outcome = normalizer.normalize(original, { policy: "Reject" });
if (outcome.status === "ok") {
  for (const segment of outcome.result.segments) sourceRangeMapper(original)(segment.range);
} else if (outcome.code === "Unresolved") {
  for (const issue of outcome.issues) sourceRangeMapper(original)(issue.range);
}
// @ts-expect-error a caller must narrow the outcome first
outcome.result;
normalizer.free();
