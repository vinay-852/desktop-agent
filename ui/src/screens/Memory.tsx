// Memory · Facts, Conflicts & Control. attachments/TRANSCRIPT.md section 07.
//
// Every fact shows where it came from and can be edited, archived or forgotten.
// A conflict is never resolved silently: it needs the user's choice.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { Icon } from "../components/Icon";
import { ReadStateView } from "../components/states/ReadStateView";
import type { Memory, MemoryExplain } from "../lib/types";

export function MemoryScreen() {
  const [explainId, setExplainId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [fact, setFact] = useState("");

  const memories = useQuery({
    queryKey: ["memories"],
    queryFn: () => request<{ items: Memory[]; count: number }>("/memories"),
  });

  const conflicts = useQuery({
    queryKey: ["memory-conflicts"],
    queryFn: () => request<{ items: { id: number; memory_a: string; memory_b: string }[]; count: number }>(
      "/memories/conflicts",
    ),
  });

  const conflictIds = new Set(
    (conflicts.data?.items ?? []).flatMap((conflict) => [conflict.memory_a, conflict.memory_b]),
  );

  const data = memories.data;
  const state = memories.isPending || !data
    ? memories.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load memory." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: Memory[]; count: number } });

  const act = async (id: string, path: string, method: "PATCH" | "DELETE", body?: unknown) => {
    await request(`/memories/${id}${path}`, { method, body });
    await memories.refetch();
  };

  return (
    <section className="memory">
      <header className="page-head">
        <div>
          <h2>Memory</h2>
          <p className="muted">What Lumi remembers about you. You are in control.</p>
        </div>
      </header>

      {adding ? (
        <form
          className="card"
          onSubmit={(event) => {
            event.preventDefault();
            if (!fact.trim()) return;
            void request("/memories", {
              method: "POST",
              body: { content: fact.trim(), kind: "fact", subject: "me", source_type: "user" },
            }).then(() => {
              setFact("");
              setAdding(false);
              void memories.refetch();
            });
          }}
        >
          <label htmlFor="new-fact">Fact to remember</label>
          <input id="new-fact" value={fact} onChange={(event) => setFact(event.target.value)} autoFocus />
          <div className="editor-actions">
            <button type="button" className="btn" onClick={() => setAdding(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={!fact.trim()}>
              Remember this
            </button>
          </div>
        </form>
      ) : null}

      <div className="memory-body">
        <ReadStateView
          state={state}
          errorTitle="Could not load memory"
          onRetry={() => void memories.refetch()}
          empty={{
            title: "Nothing remembered yet",
            hint: "Facts Lumi learns appear here. You can also add one yourself.",
            action: (
              <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
                <Icon name="plus" size="sm" /> Add a fact
              </button>
            ),
          }}
        >
          {(page) => (
            <ul className="memory-list">
              {page.items.map((memory) => {
                const conflicted = conflictIds.has(memory.id);
                return (
                  <li key={memory.id} className={conflicted ? "memory-row conflicted" : "memory-row"}>
                    <span className="memory-content">{memory.content}</span>
                    <span className="muted">
                      {memory.source_type} · learned {new Date(memory.created_at).toLocaleDateString()}
                    </span>
                    {conflicted ? (
                      <span className="badge badge-p2">
                        <span aria-hidden="true">●</span> needs your choice
                      </span>
                    ) : (
                      <span className="badge badge-p3">
                        <span aria-hidden="true">●</span> {memory.status}
                      </span>
                    )}
                    <span className="memory-actions">
                      <button type="button" className="btn btn-ghost" onClick={() => setExplainId(memory.id)}>
                        Why?
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => void act(memory.id, "", "PATCH", { status: "archived" })}
                      >
                        Stop using
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => void act(memory.id, "", "DELETE")}
                      >
                        Delete
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </ReadStateView>

        {explainId ? <Explain memoryId={explainId} onClose={() => setExplainId(null)} /> : null}
      </div>

      {conflicts.data && conflicts.data.items.length > 0 ? (
        <section className="conflict-list">
          <h3>Conflicts</h3>
          <ul>
            {conflicts.data.items.map((conflict) => (
              <li key={conflict.id}>
                <span>{conflict.memory_a} conflicts with {conflict.memory_b}</span>
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    void request(`/memories/conflicts/${conflict.id}/resolve`, {
                      method: "POST",
                      body: { keep: conflict.memory_a },
                    }).then(() => conflicts.refetch())
                  }
                >
                  Keep A
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    void request(`/memories/conflicts/${conflict.id}/resolve`, {
                      method: "POST",
                      body: { keep: conflict.memory_b },
                    }).then(() => conflicts.refetch())
                  }
                >
                  Keep B
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </section>
  );
}

function Explain({ memoryId, onClose }: { memoryId: string; onClose: () => void }) {
  const explain = useQuery({
    queryKey: ["memory-explain", memoryId],
    queryFn: () => request<MemoryExplain>(`/memories/${memoryId}/explain`),
  });

  return (
    <aside className="editor" aria-label="Why does Lumi know this?">
      <div className="editor-head">
        <h3>Why does Lumi know this?</h3>
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          Close
        </button>
      </div>
      {explain.isPending ? <p className="muted">Loading…</p> : null}
      {explain.data ? (
        <>
          <p className="memory-content">{explain.data.memory.content}</p>
          <p className="muted">
            Source: {explain.data.provenance.source_type}
            {explain.data.provenance.source_ref ? ` · ${explain.data.provenance.source_ref}` : ""}
          </p>
          <p className="muted">
            Learned {new Date(explain.data.provenance.created_at).toLocaleString()} · confidence{" "}
            {explain.data.provenance.confidence.toFixed(2)}
          </p>
          <p className="hint">
            You can edit or delete it. Deleting it also stops it being used.
          </p>
          {explain.data.provenance.history.length > 0 ? (
            <ol className="history-list">
              {explain.data.provenance.history.map((entry) => (
                <li key={entry.version}>
                  v{entry.version} {entry.kind} · {new Date(entry.at).toLocaleDateString()}
                </li>
              ))}
            </ol>
          ) : null}
        </>
      ) : null}
    </aside>
  );
}
