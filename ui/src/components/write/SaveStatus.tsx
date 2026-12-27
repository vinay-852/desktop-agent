// The three visible save outcomes, plus the conflict and failed branches.
// attachments/TRANSCRIPT.md "Save status, after a failed save".
import type { WriteState } from "../../lib/state";

export function SaveStatus<T>({
  state,
  onRetry,
  onResolveConflict,
}: {
  state: WriteState<T>;
  onRetry?: () => void;
  onResolveConflict?: (choice: "mine" | "theirs") => void;
}) {
  switch (state.phase) {
    case "idle":
      return null;
    case "saving":
      return (
        <p className="save-status" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" /> Saving…
        </p>
      );
    case "saved":
      return (
        <p className="save-status save-ok" role="status" aria-live="polite">
          <span aria-hidden="true">✓</span> Saved just now
        </p>
      );
    case "retrying":
      return (
        <p className="save-status save-warn" role="status" aria-live="polite">
          <span aria-hidden="true">●</span> Retrying {state.attempt} of {state.of} · same request, no
          duplicate
        </p>
      );
    case "conflict":
      return (
        <div className="conflict" role="alertdialog" aria-labelledby="conflict-title">
          <p id="conflict-title" className="conflict-title">
            This record changed somewhere else
          </p>
          <p className="hint">Choose what to keep. Nothing is discarded until you do.</p>
          <div className="conflict-actions">
            <button type="button" className="btn" onClick={() => onResolveConflict?.("mine")}>
              Keep mine
            </button>
            <button type="button" className="btn" onClick={() => onResolveConflict?.("theirs")}>
              Take theirs
            </button>
          </div>
        </div>
      );
    case "failed":
      return (
        <p className="save-status save-bad" role="alert">
          <span aria-hidden="true">●</span> Not saved · kept here ·{" "}
          <button type="button" className="btn btn-ghost" onClick={onRetry}>
            Try again
          </button>
        </p>
      );
  }
}
