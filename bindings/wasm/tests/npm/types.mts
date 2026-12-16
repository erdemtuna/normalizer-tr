import {
  createNormalizer,
  type ErrorCode,
  type FallbackClass,
  type FallbackReason,
  type FallbackStrategy,
  type IssueCategory,
  type LimitKind,
  type SegmentKind,
  sourceRangeMapper,
  type WasmInput,
} from "normalizer-tr";

const wasm: WasmInput = new Uint8Array();
const normalizer = await createNormalizer(wasm);
const original = "🧪 25 TL";
const outcome = normalizer.normalize(original, { policy: "Reject" });
if (outcome.status === "ok") {
  for (const segment of outcome.result.segments) {
    sourceRangeMapper(original)(segment.range);
    const kind: SegmentKind = segment.kind;
    // Result labels are open: later labels are still strings.
    const text: string = kind;
    const later: SegmentKind = "LaterKind";
    if (kind === "Cardinal") text.toUpperCase();
    later.toUpperCase();
  }
  for (const issue of outcome.result.issues) {
    const category: IssueCategory = issue.category;
    category.toUpperCase();
  }
  for (const fallback of outcome.result.fallbacks) {
    const original: IssueCategory | null = fallback.original_category;
    original?.toUpperCase();
  }
} else if (outcome.code === "Unresolved") {
  for (const issue of outcome.issues) sourceRangeMapper(original)(issue.range);
} else if (outcome.code === "LimitExceeded") {
  const limit: LimitKind = outcome.limit;
  limit.toUpperCase();
} else {
  const code: ErrorCode = outcome.code;
  code.toUpperCase();
}
// Every result label alias stays open, so a later label still type-checks.
const laterLabels: [SegmentKind, IssueCategory, FallbackClass, FallbackReason, FallbackStrategy] = [
  "LaterKind",
  "LaterCategory",
  "LaterClass",
  "LaterReason",
  "LaterStrategy",
];
void laterLabels;
// @ts-expect-error a caller must narrow the outcome first
outcome.result;
// @ts-expect-error error codes are closed in each release
const unknownCode: ErrorCode = "Timeout";
// @ts-expect-error limits are closed in each release
const unknownLimit: LimitKind = "Memory";
// @ts-expect-error result labels are strings
const numericKind: SegmentKind = 1;
void [unknownCode, unknownLimit, numericKind];
normalizer.free();
