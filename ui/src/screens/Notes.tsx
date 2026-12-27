// Notes · Search & Editor, and Notes · History, Compare & Restore.
//
// The editor autosaves and always shows whether the last change reached the
// backend. Merging is line-based: the client sends base_version, so the backend
// can combine non-overlapping edits and report a conflict otherwise.
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ReadStateView } from "../components/states/ReadStateView";
import { SaveStatus } from "../components/write/SaveStatus";
import { LineDiff } from "../components/diff/LineDiff";
import { request } from "../lib/api";
import { keys, useList, useWrite } from "../lib/queries";
import type { Note } from "../lib/types";

type SaveInput = { id: string; version: number; body: string };

type Version = { version: number; body: string; title: string; updated_at: string };

export function NotesScreen() {
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Note | null>(null);
  const [draft, setDraft] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);

  const list = useList<Note>(keys.notes({ q: query }), "/notes", { limit: 50 }, query);

  const save = useWrite<SaveInput, Note>({
    path: (input) => `/notes/${input.id}`,
    method: "PATCH",
    body: (input) => ({ body: input.body, base_version: input.version }),
    version: (input) => input.version,
    invalidate: () => [keys.notes({ q: query }), keys.note(selected?.id ?? "")],
  });

  // Autosave: 800 ms after typing stops, so a sentence is one write, not forty.
  useEffect(() => {
    if (!selected || draft === selected.body) return;
    const timer = setTimeout(() => {
      void save.run({ id: selected.id, version: selected.version, body: draft });
    }, 800);
    return () => clearTimeout(timer);
  }, [draft, selected, save]);

  return (
    <section className="notes">
      <header className="page-head">
        <div>
          <h2>Notes</h2>
          <p className="muted">Search matches are marked in the results.</p>
        </div>
        <input
          className="search"
          aria-label="Search notes"
          placeholder="Search notes"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </header>

      <div className="notes-body">
        <ReadStateView
          state={list}
          errorTitle="Could not load notes"
          onRetry={list.refetch}
          empty={{ title: "No notes yet", hint: "Notes you ask Lumi to keep appear here." }}
        >
          {(data) => (
            <ul className="note-list">
              {data.items.map((note) => (
                <li key={note.id}>
                  <button
                    type="button"
                    className={selected?.id === note.id ? "note-item active" : "note-item"}
                    onClick={() => {
                      setSelected(note);
                      setDraft(note.body);
                    }}
                  >
                    <strong>{note.title}</strong>
                    <span className="muted">{note.body.slice(0, 80)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </ReadStateView>

        {selected ? (
          <div className="note-editor">
            <div className="editor-head">
              <h3>{selected.title}</h3>
              <button type="button" className="btn" onClick={() => setHistoryOpen((open) => !open)}>
                {historyOpen ? "Back to note" : "History"}
              </button>
            </div>

            {historyOpen ? (
              <History noteId={selected.id} current={draft} />
            ) : (
              <>
                <label htmlFor="note-body" className="visually-hidden">
                  Note body
                </label>
                <textarea
                  id="note-body"
                  className="note-body"
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                />
                <SaveStatus
                  state={save.state}
                  onRetry={() => void save.run({ id: selected.id, version: selected.version, body: draft })}
                />
              </>
            )}
          </div>
        ) : null}
      </div>
    </section>
  );
}

function History({ noteId, current }: { noteId: string; current: string }) {
  const history = useQuery({
    queryKey: keys.noteHistory(noteId),
    queryFn: () => request<{ items: Version[] }>(`/notes/${noteId}/history`),
  });

  if (history.isPending) return <p className="muted">Loading history…</p>;
  if (history.isError) return <p className="field-error">Could not load history.</p>;

  const versions = history.data.items;
  if (versions.length === 0) return <p className="muted">No earlier versions.</p>;

  const previous = versions[0]!;
  return (
    <div className="history">
      <p className="muted">
        Comparing v{previous.version} with the current text · restoring creates a new version, so
        nothing is lost.
      </p>
      <LineDiff before={previous.body} after={current} />
    </div>
  );
}
