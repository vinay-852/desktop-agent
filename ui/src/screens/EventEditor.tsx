// Event Editor · Repeats & Date Phrases.
import { useState } from "react";
import { parseWhen } from "../lib/nlp";
import { SaveStatus } from "../components/write/SaveStatus";
import { useWrite } from "../lib/queries";
import type { Recurrence } from "../lib/types";

type CreateInput = { title: string; starts_at: string; ends_at: string; recurrence: Recurrence | null };

export function EventEditor({ onCreated }: { onCreated?: () => void }) {
  const [title, setTitle] = useState("");
  const [phrase, setPhrase] = useState("");
  const [scope, setScope] = useState<"only" | "following" | "all">("following");

  const parsed = parseWhen(phrase);

  const create = useWrite<CreateInput, unknown>({
    path: () => "/calendar",
    method: "POST",
    body: (input) => ({
      title: input.title,
      starts_at: input.starts_at,
      ends_at: input.ends_at,
      recurrence: input.recurrence,
    }),
    invalidate: () => [["calendar"]],
  });

  const submit = () => {
    if (!parsed || !title.trim()) return;
    const end = new Date(parsed.start);
    end.setHours(end.getHours() + 1);
    void create.run({
      title: title.trim(),
      starts_at: parsed.start.toISOString(),
      ends_at: end.toISOString(),
      recurrence: parsed.freq
        ? {
            freq: parsed.freq,
            byweekday: parsed.byweekday ?? undefined,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          }
        : null,
    });
    onCreated?.();
  };

  return (
    <form className="editor event-editor" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <div className="editor-head"><h3>New event</h3></div>

      <label htmlFor="event-title">Title *</label>
      <input id="event-title" value={title} onChange={(event) => setTitle(event.target.value)} />

      <label htmlFor="event-when">When (type it in words)</label>
      <input
        id="event-when"
        value={phrase}
        placeholder="every wednesday 3pm"
        onChange={(event) => setPhrase(event.target.value)}
      />

      {parsed ? (
        <p className="understood" role="status">
          <span aria-hidden="true">✦</span> Understood as: <strong>{parsed.echo}</strong>
        </p>
      ) : phrase ? (
        <p className="field-error" role="alert">
          Could not read that date. Try “every wednesday 3pm”.
        </p>
      ) : null}

      <fieldset className="scope">
        <legend>This repeats. Which events change?</legend>
        {(
          [
            ["only", "Only this event", "This one becomes an exception"],
            ["following", "This and following events", "Starts a new series here"],
            ["all", "All events", "Changes the whole series"],
          ] as const
        ).map(([value, label, hint]) => (
          <label key={value} className="scope-option">
            <input
              type="radio"
              name="scope"
              value={value}
              checked={scope === value}
              onChange={() => setScope(value)}
            />
            <span>
              <strong>{label}</strong>
              <span className="muted"> — {hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <SaveStatus state={create.state} />

      <div className="editor-actions">
        <button type="submit" className="btn btn-primary" disabled={!parsed || !title.trim()}>
          Save event
        </button>
      </div>
    </form>
  );
}
