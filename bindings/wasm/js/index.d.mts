export type AmbiguityPolicy = "Preserve" | "Reject" | "Fallback";
export type WasmInput = string | URL | Request | Response | BufferSource | WebAssembly.Module;
export type HintKind =
  | "Cardinal" | "Digits" | "Date" | "Time" | "Ordinal"
  | "Roman" | "Range" | "Telephone" | "Electronic";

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

export interface Segment {
  range: SourceRange;
  kind: string;
  text: string;
  rule_id: string;
}

export interface Issue {
  range: SourceRange;
  category: string;
  explanation: string;
}

export interface FallbackDiagnostic {
  range: SourceRange;
  attempted_class: string;
  reason: string;
  original_category: string | null;
  strategy: string;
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

export type NormalizeOutcome =
  | { status: "ok"; result: NormalizeResult }
  | ({
      status: "error";
      message: string;
    } & (
      | { code: "Unresolved"; issues: Issue[] }
      | { code: "LimitExceeded"; limit: "Input" | "Hints" | "Candidates" | "Result" }
      | {
          code: "InvalidOptions" | "InvalidInput" | "InvalidHint"
            | "InvalidConfiguration" | "Cancelled" | "Internal";
        }
    ));

export interface Normalizer {
  normalize(input: string, options?: NormalizeOptions): NormalizeOutcome;
  free(): void;
}

export function createNormalizer(moduleOrPath?: WasmInput | Promise<WasmInput>): Promise<Normalizer>;
export function sourceRangeMapper(input: string): (range: SourceRange) => Utf16Range;
