// Type-only contract between the playground page and its worker; it is not deployed.
import type {
  FallbackDiagnostic,
  Issue,
  NormalizeOutcome,
  NormalizeResult,
  Segment,
  Utf16Range,
} from "../js/index.d.mts";

/** A page-to-worker request; replies echo `id` so the page can drop stale results. */
export interface NormalizeRequest {
  id: number;
  input: string;
}

/** A record the worker annotated with its JS string (UTF-16) range. */
export type Inspected<Entry> = Entry & { utf16: Utf16Range };

export type InspectableRecord = Inspected<Segment> | Inspected<Issue> | Inspected<FallbackDiagnostic>;

export interface InspectedResult extends Omit<NormalizeResult, "segments" | "issues" | "fallbacks"> {
  segments: Inspected<Segment>[];
  issues: Inspected<Issue>[];
  fallbacks: Inspected<FallbackDiagnostic>[];
}

type UnresolvedOutcome = Extract<NormalizeOutcome, { code: "Unresolved" }>;

export type InspectedError =
  | Exclude<NormalizeOutcome, { status: "ok" } | UnresolvedOutcome>
  | (Omit<UnresolvedOutcome, "issues"> & { issues: Inspected<Issue>[] });

export type InspectedOutcome = { status: "ok"; result: InspectedResult } | InspectedError;

export type WorkerReply = { id: number; outcomes: InspectedOutcome[] } | { id: number; fatal: true };
