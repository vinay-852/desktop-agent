// Notes · Search & Editor, and Notes · History, Compare & Restore.
// attachments/TRANSCRIPT.md section 02.
//
// Libraries do the heavy parts: TipTap edits, React Aria provides the tabs (with
// arrow-key navigation), TanStack Query owns the data, and `diff` compares
// versions. The backend does the search, merging and history.
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import { toast } from "sonner";
import { Pin, PinOff } from "lucide-react";
import { Icon } from "../components/Icon";
import { Illustration } from "../components/Illustration";
import { SaveStatus } from "../components/write/SaveStatus";
import { LineDiff } from "../components/diff/LineDiff";
import { request } from "../lib/api";
import { useAutosave } from "../lib/useAutosave";
import type { Collection, Note } from "../lib/types";

const NoteEditor = lazy(() => import("../components/NoteEditor"));

type TabKey = "all" | "pinned" | "trash";
type Row = { id: string; title: string; snippet: string; pinned: boolean; updated_at: string | null };
type SearchHit = { id: string; title: string; snippet: string };
type HistoryEntry = {
  version: number;
  change_kind: string;
  changed_at: string;
  before: { body?: string; title?: string } | null;
  after: { body?: string; title?: string } | null;
};

const TABS: { id: TabKey; label: string }[] = [
  { id: "all", label: "All" },
  { id: "pinned", label: "Pinned" },
  { id: "trash", label: "Trash" },
];

/** The first lines of a note, without Markdown punctuation, for the list. */
function preview(body: string): string {
  return body.replace(/[#>*_`~-]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 120);
}

/** Search snippets wrap the matched word in square brackets: mark them. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(\[[^\]]+\])/g);
  return (
    <>
      {parts.map((part, index) =>
        /^\[[^\]]+\]$/.test(part) ? <mark key={index}>{part.slice(1, -1)}</mark> : part,
      )}
    </>
  );
}

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

export function NotesScreen() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabKey>("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const q = useDebounced(search.trim(), 250);

  const refresh = useCallback(
    () => void queryClient.invalidateQueries({ queryKey: ["notes"] }),
    [queryClient],
  );

  const counts = useQuery({
    queryKey: ["notes", "counts"],
    queryFn: async () => {
      const [all, pinned, trash] = await Promise.all([
        request<Collection<Note>>("/notes?limit=200"),
        request<Collection<Note>>("/notes?limit=200&pinned=true"),
        request<Collection<Note>>("/notes?limit=200&trashed=true"),
      ]);
      return { all: all.count, pinned: pinned.count, trash: trash.count };
    },
  });

  const list = useQuery({
    queryKey: ["notes", "list", tab, q],
    queryFn: async (): Promise<Row[]> => {
      if (q) {
        // Search covers every live note; the backend ranks and snippets it.
        const hits = await request<Collection<SearchHit>>(
          `/search?q=${encodeURIComponent(q)}&kind=note&limit=50`,
        );
        return hits.items.map((hit) => ({
          id: hit.id,
          title: hit.title,
          snippet: hit.snippet,
          pinned: false,
          updated_at: null,
        }));
      }
      const suffix = tab === "pinned" ? "&pinned=true" : tab === "trash" ? "&trashed=true" : "";
      const page = await request<Collection<Note>>(`/notes?limit=100${suffix}`);
      return page.items.map((note) => ({
        id: note.id,
        title: note.title,
        snippet: preview(note.body),
        pinned: note.pinned,
        updated_at: note.updated_at,
      }));
    },
  });

  const create = async () => {
    try {
      const note = await request<Note>("/notes", { method: "POST", body: { title: "Untitled", body: "" } });
      setTab("all");
      setSearch("");
      setSelectedId(note.id);
      refresh();
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "The note could not be created.");
    }
  };

  const rows = list.data ?? [];
  const searching = q.length > 0;

  return (
    <section className="notes">
      <header className="page-head">
        <div>
          <h2>Notes</h2>
          <p className="muted">Search matches are marked in the results.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-primary" onClick={() => void create()}>
            <Icon name="plus" size="sm" /> New note
          </button>
        </div>
      </header>

      <div className="notes-layout">
        <div className="notes-list-pane">
          <span className="search-wrap notes-search">
            <Icon name="search" size="sm" />
            <input
              aria-label="Search notes"
              placeholder="Search notes"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            {search ? (
              <button type="button" className="btn btn-ghost" aria-label="Clear search" onClick={() => setSearch("")}>
                <Icon name="x" size="sm" />
              </button>
            ) : null}
          </span>

          <Tabs
            selectedKey={tab}
            onSelectionChange={(key) => {
              setTab(key as TabKey);
              setSelectedId(null);
            }}
          >
            <TabList aria-label="Notes" className="note-tabs">
              {TABS.map((item) => (
                <Tab key={item.id} id={item.id} className="note-tab">
                  {item.label}
                  <span className="note-tab-count">{counts.data?.[item.id] ?? "–"}</span>
                </Tab>
              ))}
            </TabList>
            {TABS.map((item) => (
              <TabPanel key={item.id} id={item.id} className="note-tab-panel" shouldForceMount={false}>
                {item.id === tab ? (
                  <NoteList
                    rows={rows}
                    loading={list.isPending}
                    error={list.isError}
                    onRetry={() => void list.refetch()}
                    searching={searching}
                    query={q}
                    tab={tab}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                    onCreate={() => void create()}
                    onClear={() => setSearch("")}
                  />
                ) : null}
              </TabPanel>
            ))}
          </Tabs>
          {searching ? <p className="hint">Search looks through every note, not only this tab.</p> : null}
        </div>

        <div className="notes-editor-pane">
          {selectedId ? (
            <NotePanel
              key={selectedId}
              id={selectedId}
              onChanged={refresh}
              onGone={() => setSelectedId(null)}
            />
          ) : (
            <div className="state-panel">
              <Illustration name="ill-empty-list" />
              <p className="state-title">Select a note</p>
              <p className="state-hint">Pick one from the list, or start a new one.</p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function NoteList({
  rows,
  loading,
  error,
  onRetry,
  searching,
  query,
  tab,
  selectedId,
  onSelect,
  onCreate,
  onClear,
}: {
  rows: Row[];
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  searching: boolean;
  query: string;
  tab: TabKey;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onClear: () => void;
}) {
  if (loading) {
    return (
      <div className="skeleton" aria-busy="true" aria-label="Loading notes">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="skeleton-row" />
        ))}
      </div>
    );
  }
  if (error) {
    return (
      <div className="state-panel">
        <Illustration name="ill-error" />
        <p className="state-title">Could not load notes</p>
        <p className="state-hint">Nothing was changed.</p>
        <div className="state-action">
          <button type="button" className="btn btn-primary" onClick={onRetry}>
            <Icon name="refresh-cw" size="sm" /> Try again
          </button>
        </div>
      </div>
    );
  }
  if (rows.length === 0) {
    if (searching) {
      return (
        <div className="state-panel">
          <Illustration name="ill-empty-search" />
          <p className="state-title">No matches for “{query}”</p>
          <p className="state-hint">Try fewer words or remove a filter.</p>
          <div className="state-action">
            <button type="button" className="btn" onClick={onClear}>
              Clear filters
            </button>
          </div>
        </div>
      );
    }
    const copy = {
      all: { title: "No notes yet", hint: "Write one, or ask Lumi to keep something." },
      pinned: { title: "Nothing pinned", hint: "Pin a note to keep it at the top." },
      trash: { title: "Trash is empty", hint: "Deleted notes wait here until you restore them." },
    }[tab];
    return (
      <div className="state-panel">
        <Illustration name={tab === "trash" ? "ill-empty-inbox" : "ill-empty-list"} />
        <p className="state-title">{copy.title}</p>
        <p className="state-hint">{copy.hint}</p>
        {tab === "all" ? (
          <div className="state-action">
            <button type="button" className="btn btn-primary" onClick={onCreate}>
              <Icon name="plus" size="sm" /> New note
            </button>
          </div>
        ) : null}
      </div>
    );
  }
  return (
    <ul className="note-list">
      {rows.map((row) => (
        <li key={row.id}>
          <button
            type="button"
            className={row.id === selectedId ? "note-item active" : "note-item"}
            aria-current={row.id === selectedId ? "true" : undefined}
            onClick={() => onSelect(row.id)}
          >
            <span className="note-item-head">
              <strong>{row.title || "Untitled"}</strong>
              {row.pinned ? <Pin size={13} strokeWidth={1.5} aria-label="Pinned" /> : null}
            </span>
            <span className="note-item-snippet muted">
              {searching ? <Snippet text={row.snippet} /> : row.snippet || "Empty note"}
            </span>
            {row.updated_at ? (
              <span className="note-item-time muted">
                {new Date(row.updated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              </span>
            ) : null}
          </button>
        </li>
      ))}
    </ul>
  );
}

function NotePanel({ id, onChanged, onGone }: { id: string; onChanged: () => void; onGone: () => void }) {
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: ["notes", "detail", id],
    queryFn: () => request<Note>(`/notes/${id}`, { method: "GET" }),
    // A trashed note is fetched through the list, because the detail route hides it.
    retry: false,
  });
  const trashed = useQuery({
    queryKey: ["notes", "trashed-one", id],
    enabled: detail.isError,
    queryFn: async () => {
      const page = await request<Collection<Note>>("/notes?limit=200&trashed=true");
      const found = page.items.find((note) => note.id === id);
      if (!found) throw new Error("not found");
      return found;
    },
  });

  const note = detail.data ?? trashed.data ?? null;

  if (detail.isPending || (detail.isError && trashed.isPending)) {
    return <p className="muted">Loading…</p>;
  }
  if (!note) {
    return (
      <div className="state-panel">
        <Illustration name="ill-not-found" />
        <p className="state-title">That note is gone</p>
        <p className="state-hint">It may have been removed in another window.</p>
        <div className="state-action">
          <button type="button" className="btn" onClick={onGone}>
            Back to the list
          </button>
        </div>
      </div>
    );
  }
  return (
    <NoteBody
      note={note}
      onChanged={() => {
        void queryClient.invalidateQueries({ queryKey: ["notes"] });
        onChanged();
      }}
      onGone={onGone}
    />
  );
}

function NoteBody({ note, onChanged, onGone }: { note: Note; onChanged: () => void; onGone: () => void }) {
  const queryClient = useQueryClient();
  const isTrashed = note.deleted_at !== null;
  const [title, setTitle] = useState(note.title);
  const [revision, setRevision] = useState(0);
  const [latest, setLatest] = useState(note);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [draftBody, setDraftBody] = useState(note.body);

  const autosave = useAutosave({
    note: isTrashed ? null : note,
    onSaved: (saved) => {
      setLatest(saved);
      queryClient.setQueryData(["notes", "detail", saved.id], saved);
      void queryClient.invalidateQueries({ queryKey: ["notes", "list"] });
    },
    onMerged: (saved) => {
      // The server combined someone else's edit with this one; show the result.
      setDraftBody(saved.body);
      setRevision((value) => value + 1);
    },
  });

  const togglePin = async () => {
    try {
      await request(`/notes/${note.id}`, { method: "PATCH", body: { pinned: !latest.pinned, version: latest.version } });
      toast(latest.pinned ? "Unpinned" : "Pinned to the top");
      onChanged();
      const fresh = await request<Note>(`/notes/${note.id}`);
      setLatest(fresh);
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "Could not change the pin.");
    }
  };

  const moveToTrash = async () => {
    try {
      await autosave.flush();
      await request(`/notes/${note.id}`, { method: "DELETE" });
      onChanged();
      onGone();
      toast("Moved to Trash", {
        action: {
          label: "Undo",
          onClick: () => {
            void request(`/notes/${note.id}/restore`, { method: "POST" }).then(onChanged);
          },
        },
      });
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "The note could not be deleted.");
    }
  };

  const restore = async () => {
    try {
      await request(`/notes/${note.id}/restore`, { method: "POST" });
      toast("Restored");
      onChanged();
      onGone();
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "The note could not be restored.");
    }
  };

  return (
    <div className="note-body">
      <div className="note-head">
        <input
          className="note-title"
          aria-label="Title"
          value={title}
          readOnly={isTrashed}
          placeholder="Untitled"
          onChange={(event) => {
            setTitle(event.target.value);
            autosave.change({ title: event.target.value });
          }}
        />
        <div className="note-actions">
          {isTrashed ? (
            <button type="button" className="btn btn-primary" onClick={() => void restore()}>
              <Icon name="rotate-ccw" size="sm" /> Restore
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn"
                aria-pressed={latest.pinned}
                onClick={() => void togglePin()}
              >
                {latest.pinned ? <PinOff size={14} strokeWidth={1.5} /> : <Pin size={14} strokeWidth={1.5} />}{" "}
                {latest.pinned ? "Unpin" : "Pin"}
              </button>
              <button
                type="button"
                className="btn"
                aria-expanded={historyOpen}
                onClick={() => setHistoryOpen((open) => !open)}
              >
                <Icon name="history" size="sm" /> History
              </button>
              <button type="button" className="btn btn-danger" onClick={() => void moveToTrash()}>
                <Icon name="trash-2" size="sm" /> Delete
              </button>
            </>
          )}
        </div>
      </div>

      {isTrashed ? (
        <div className="banner banner-amber" role="status">
          <Icon name="trash-2" size="md" />
          <span>This note is in the Trash. Restore it to edit.</span>
        </div>
      ) : null}

      <div className="note-meta muted">
        Edited {new Date(latest.updated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })} ·
        version {latest.version}
      </div>

      <Suspense fallback={<p className="muted">Loading editor…</p>}>
        <NoteEditor
          noteId={note.id}
          markdown={draftBody}
          editable={!isTrashed}
          externalRevision={revision}
          onChange={(next) => {
            setDraftBody(next);
            autosave.change({ body: next });
          }}
        />
      </Suspense>

      <SaveStatus
        state={autosave.state}
        onRetry={autosave.retry}
        onResolveConflict={(choice) => {
          if (choice === "mine") void autosave.keepMine();
          else {
            autosave.useTheirs();
            setRevision((value) => value + 1);
          }
        }}
      />

      {historyOpen && !isTrashed ? (
        <History
          noteId={note.id}
          current={draftBody}
          onRestored={(saved) => {
            setLatest(saved);
            setDraftBody(saved.body);
            setTitle(saved.title);
            setRevision((value) => value + 1);
            queryClient.setQueryData(["notes", "detail", saved.id], saved);
            onChanged();
          }}
        />
      ) : null}
    </div>
  );
}

function History({
  noteId,
  current,
  onRestored,
}: {
  noteId: string;
  current: string;
  onRestored: (note: Note) => void;
}) {
  const [chosen, setChosen] = useState<number | null>(null);
  const history = useQuery({
    queryKey: ["notes", "history", noteId],
    queryFn: () => request<Collection<HistoryEntry>>(`/notes/${noteId}/history`),
  });

  // Only versions that carry text can be compared or restored.
  const versions = useMemo(
    () =>
      (history.data?.items ?? [])
        .filter((entry) => typeof entry.after?.body === "string")
        .sort((a, b) => b.version - a.version),
    [history.data],
  );

  if (history.isPending) return <p className="muted">Loading history…</p>;
  if (history.isError) return <p className="field-error" role="alert">Could not load history.</p>;
  if (versions.length < 2) return <p className="muted">No earlier versions yet. Edits are recorded as you make them.</p>;

  const older = versions.slice(1);
  const picked = older.find((entry) => entry.version === chosen) ?? older[0]!;
  const nextVersion = versions[0]!.version + 1;

  const restore = async () => {
    try {
      const latest = await request<Note>(`/notes/${noteId}`);
      const saved = await request<Note>(`/notes/${noteId}`, {
        method: "PATCH",
        body: { body: picked.after!.body, title: picked.after!.title ?? latest.title, version: latest.version },
      });
      toast(`Restored v${picked.version} as a new version`);
      onRestored(saved);
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "That version could not be restored.");
    }
  };

  return (
    <section className="history" aria-label="Version history">
      <div className="history-layout">
        <ol className="version-list" aria-label="Versions">
          {versions.map((entry, index) => (
            <li key={entry.version}>
              <button
                type="button"
                className={entry.version === picked.version ? "version active" : "version"}
                disabled={index === 0}
                aria-current={entry.version === picked.version ? "true" : undefined}
                onClick={() => setChosen(entry.version)}
              >
                <strong>v{entry.version}</strong>
                {index === 0 ? <span className="badge badge-ok">Current</span> : null}
                <span className="muted">
                  {new Date(entry.changed_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                </span>
              </button>
            </li>
          ))}
        </ol>
        <div className="history-diff">
          <div className="history-head">
            <p className="muted">
              Comparing <strong>v{picked.version}</strong> with what you have now
            </p>
            <button type="button" className="btn btn-primary" onClick={() => void restore()}>
              <Icon name="rotate-ccw" size="sm" /> Restore v{picked.version}
            </button>
          </div>
          <LineDiff before={picked.after?.body ?? ""} after={current} />
          <p className="hint">
            <Icon name="info" size="sm" /> Restoring makes a new version (v{nextVersion}) with the old text.
            Nothing is deleted from the history.
          </p>
        </div>
      </div>
    </section>
  );
}
