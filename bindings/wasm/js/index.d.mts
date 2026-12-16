export type AmbiguityPolicy = "Preserve" | "Reject" | "Fallback";
type WasmModule = typeof globalThis extends {
  WebAssembly: { Module: abstract new (...args: never[]) => infer Module };
}
  ? Module
  : never;
export type WasmInput = string | URL | Request | Response | ArrayBuffer | ArrayBufferView | WasmModule;
export type HintKind =
  | "Cardinal"
  | "Digits"
  | "Date"
  | "Time"
  | "Ordinal"
  | "Roman"
  | "Range"
  | "Telephone"
  | "Electronic";

/** Half-open original-source UTF-8 byte range. */
export interface SourceRange {
  start: number;
  end: number;
}

/** Half-open JS string (UTF-16 code unit) range. */
export interface Utf16Range {
  start: number;
  end: number;
}

export interface Hint extends SourceRange {
  kind: HintKind;
}

export interface NormalizeOptions {
  policy?: AmbiguityPolicy;
  hints?: readonly Hint[];
}

/**
 * Result labels list this version's values for editor completion. The sets are
 * open: a later minor release can add labels, so any other string is accepted.
 */
type OpenLabel<Known extends string> = Known | (string & {});

export type SegmentKind = OpenLabel<
  | "Verbatim"
  | "Unresolved"
  | "Cardinal"
  | "Ordinal"
  | "Decimal"
  | "Digits"
  | "Percent"
  | "Money"
  | "Unit"
  | "Date"
  | "Time"
  | "Abbreviation"
  | "Range"
  | "Telephone"
  | "Iban"
  | "Roman"
  | "Electronic"
  | "Symbol"
  | "Fallback"
  | "Pronunciation"
>;
export type IssueCategory = OpenLabel<
  "Ambiguous" | "InvalidExpression" | "ProtectedIdentifier" | "Unsupported" | "UnknownAbbreviation"
>;
export type FallbackClass = OpenLabel<
  | "Number"
  | "Date"
  | "Time"
  | "Percent"
  | "Quantity"
  | "Abbreviation"
  | "Identifier"
  | "Roman"
  | "Electronic"
  | "Expression"
  | "Symbol"
  | "Pronunciation"
>;
export type FallbackReason = OpenLabel<
  | "MissingIntent"
  | "LeadingZeroes"
  | "InvalidForm"
  | "ProtectedIdentifier"
  | "UnsupportedForm"
  | "UnapprovedAbbreviation"
  | "UnhandledSymbol"
>;
export type FallbackStrategy = OpenLabel<
  "PreferredNumber" | "PreferredDate" | "PreferredTime" | "SurfaceDate" | "SurfaceTime" | "Literal" | "UnicodeCodePoint"
>;
/** Closed in each release; a later minor release can add limits. */
export type LimitKind = "Input" | "Hints" | "Candidates" | "Result";
/** Closed in each release; a later minor release can add codes. */
export type ErrorCode =
  | "InvalidOptions"
  | "InvalidInput"
  | "InvalidHint"
  | "InvalidConfiguration"
  | "LimitExceeded"
  | "Cancelled"
  | "DeadlineExceeded"
  | "Unresolved"
  | "Internal";

export interface Segment {
  range: SourceRange;
  kind: SegmentKind;
  text: string;
  rule_id: string;
}

export interface Issue {
  range: SourceRange;
  category: IssueCategory;
  /** Human-readable text, not a stable contract; may change in any release. Use category instead. */
  explanation: string;
}

export interface FallbackDiagnostic {
  range: SourceRange;
  attempted_class: FallbackClass;
  reason: FallbackReason;
  original_category: IssueCategory | null;
  strategy: FallbackStrategy;
}

export interface NormalizeResult {
  normalized_text: string;
  locale: string;
  normalizer_id: string;
  complete: boolean;
  segments: Segment[];
  issues: Issue[];
  fallbacks: FallbackDiagnostic[];
  fallback_used: boolean;
}

/**
 * Error codes and limits are closed in each release, but later minor releases can
 * add members. Keep a default branch instead of relying on `never` exhaustiveness.
 */
export type NormalizeOutcome =
  | { status: "ok"; result: NormalizeResult }
  | ({
      status: "error";
      /** Human-readable text, not a stable contract; may change in any release. Use code and limit instead. */
      message: string;
    } & (
      | { code: "Unresolved"; issues: Issue[] }
      | { code: "LimitExceeded"; limit: LimitKind }
      | { code: Exclude<ErrorCode, "Unresolved" | "LimitExceeded"> }
    ));

export interface Normalizer {
  normalize(input: string, options?: NormalizeOptions): NormalizeOutcome;
  free(): void;
}

/**
 * Use the matching WASM asset for this package version.
 * If an incompatible instance is cached by the bindings, restart the worker or process.
 */
export function createNormalizer(moduleOrPath?: WasmInput | Promise<WasmInput>): Promise<Normalizer>;
export function sourceRangeMapper(input: string): (range: SourceRange) => Utf16Range;
