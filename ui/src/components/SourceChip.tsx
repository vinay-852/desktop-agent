// A citation is content, not decoration: it opens on hover, on keyboard focus
// and on touch, and its popover is reachable by Tab.
// attachments/TRANSCRIPT.md "Knowledge · Contradictions & Quality".
import { useId, useState } from "react";
import type { Source } from "../lib/types";

export function SourceChip({ index, source }: { index: number; source: Source }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const label = source.path ?? source.document;

  return (
    <span className="source-chip-wrap">
      <button
        type="button"
        className="source-chip"
        aria-expanded={open}
        aria-controls={panelId}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen((value) => !value)}
      >
        [{index}]
        <span className="visually-hidden"> source: {label}</span>
      </button>
      {open ? (
        <span className="source-popover" id={panelId} role="note">
          <strong>{source.document}</strong>
          {source.path ? <span className="muted"> {source.path}</span> : null}
          {source.excerpt ? <span className="source-excerpt">{source.excerpt}</span> : null}
          {source.score !== undefined ? (
            <span className="muted">relevance {source.score.toFixed(2)}</span>
          ) : null}
        </span>
      ) : null}
    </span>
  );
}
