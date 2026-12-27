// The shared state vocabulary. Every screen in the app renders from these two
// unions and nothing else; see docs/ui-architecture.md.
//
// ReadState is the six states the design document requires on every list screen
// (attachments/TRANSCRIPT.md "List States · Loading, Empty, Error, Offline").
// "empty" and "noResults" are deliberately distinct: the difference is whether a
// filter is active, not whether the result set happens to be empty.

export type ApiError = {
  code: string;
  message: string;
  requestId?: string;
  details?: Record<string, unknown>;
};

export type ReadState<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "empty" }
  | { status: "noResults"; query: string }
  | { status: "error"; error: ApiError }
  | { status: "offline"; lastGoodAt: string; data: T | null }
  | { status: "stale"; data: T; since: string };

// WriteState is the five-phase write flow plus idle, from the design document's
// "Save status, after a failed save" and the conflict dialog.
export type WriteState<T> =
  | { phase: "idle" }
  | { phase: "saving"; optimistic: T }
  | { phase: "saved"; at: string; version: number }
  | { phase: "retrying"; attempt: number; of: number }
  | { phase: "conflict"; mine: T; theirs: T; combined?: T }
  | { phase: "failed"; error: ApiError; local: T };

// Long-running work uses one vocabulary everywhere: chat replies, jobs,
// uploads, indexing and workflow runs.
export type RunState =
  | "queued"
  | "running"
  | "paused"
  | "done"
  | "failed"
  | "stopped"
  | "resumed"
  | "undone";

export function isFiltered(query: { q?: string; [k: string]: unknown }): boolean {
  return Boolean(query.q && query.q.trim().length > 0);
}

// Turn a fetch failure into a ReadState. Kept in one place so every screen maps
// "the backend is down" to the same state.
export function toReadError(error: unknown, hadData: boolean): ReadState<never> {
  if (error instanceof TypeError) {
    return { status: "offline", lastGoodAt: new Date().toISOString(), data: null };
  }
  const api = error as Partial<ApiError>;
  return {
    status: "error",
    error: {
      code: api.code ?? "internal_error",
      message: api.message ?? "Something went wrong.",
      requestId: api.requestId,
      details: api.details,
    },
  };
}
