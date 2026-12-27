// Knowledge · Indexing & Repair, and Contradictions & Quality.
// attachments/TRANSCRIPT.md section 06.
//
// Indexing is a job, so it uses the shared run vocabulary. A contradiction is
// never auto-resolved: both sources are shown and the user chooses.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Group, Panel, Separator } from "react-resizable-panels";
import { request } from "../lib/api";
import { ChartFigure, LineChart } from "../components/ChartFigure";
import { ReadStateView } from "../components/states/ReadStateView";
import { MultiSelect } from "../components/MultiSelect";
import { SourceChip } from "../components/SourceChip";
import { Icon } from "../components/Icon";
import { SafeMarkdown } from "../components/SafeMarkdown";
import type { AskResponse, Contradiction, EvalRun, IndexStatus } from "../lib/types";

type Tab = "index" | "quality";

export function KnowledgeScreen() {
  const [tab, setTab] = useState<Tab>("index");

  return (
    <section className="knowledge">
      <header className="page-head">
        <div>
          <h2>Knowledge</h2>
          <p className="muted">What Lumi has read, and where it disagrees.</p>
        </div>
        <div className="segmented" role="radiogroup" aria-label="Section">
          {(["index", "quality"] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={tab === value}
              className={tab === value ? "segmented-item active" : "segmented-item"}
              onClick={() => setTab(value)}
            >
              {value === "index" ? "Indexing & repair" : "Contradictions & quality"}
            </button>
          ))}
        </div>
      </header>

      {tab === "index" ? <IndexPanel /> : <QualityPanel />}
    </section>
  );
}

function IndexPanel() {
  // Both pickers are multi-select: index several folders in one go.
  const [selectedWorkspaces, setSelectedWorkspaces] = useState<string[]>([]);
  const [selectedFolders, setSelectedFolders] = useState<string[]>([]);
  const [started, setStarted] = useState<string | null>(null);

  const workspaces = useQuery({
    queryKey: ["workspaces"],
    queryFn: () => request<{ items: { name: string; path: string }[] }>("/workspaces"),
  });
  const listing = useQuery({
    queryKey: ["files", selectedWorkspaces[0] ?? ""],
    enabled: selectedWorkspaces.length > 0,
    queryFn: () =>
      request<{ items: { name: string; type: string }[] }>(
        `/files?workspace=${encodeURIComponent(selectedWorkspaces[0]!)}&path=`,
      ),
  });
  const folderOptions = (listing.data?.items ?? [])
    .filter((item) => item.type === "dir")
    .map((item) => ({ value: item.name, label: item.name }));

  const status = useQuery({
    queryKey: ["index", selectedWorkspaces],
    queryFn: () => request<IndexStatus>("/index"),
    refetchInterval: started ? 2000 : false,
  });

  const data = status.data;
  const state = status.isPending || !data
    ? status.isError
      ? ({ status: "error", error: { code: "error", message: "Could not read the index." } } as const)
      : ({ status: "loading" } as const)
    : data.documents_detail.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: IndexStatus });

  const scan = async () => {
    // The backend walks the folder and queues a job, so this is the "add to
    // index" action, not just a re-scan.
    const started = await request<{ job_id: string }>("/index/scan", {
      method: "POST",
      body: {
        workspace: selectedWorkspaces[0] ?? "workspace",
        paths: selectedFolders.length > 0 ? selectedFolders : [""],
      },
    });
    setStarted(started.job_id);
    await status.refetch();
  };

  const failed = (data?.documents_detail ?? []).filter((doc) => doc.status === "failed" || doc.error);

  return (
    <>
      <div className="index-actions">
        <MultiSelect
          label="Workspace"
          emptyLabel="Every workspace"
          options={(workspaces.data?.items ?? []).map((item) => ({ value: item.name, label: item.name }))}
          selected={selectedWorkspaces}
          onChange={(next) => {
            setSelectedWorkspaces(next);
            setSelectedFolders([]);
          }}
        />
        <MultiSelect
          label="Folders"
          emptyLabel={selectedWorkspaces.length === 0 ? "Pick a workspace first" : "The whole workspace"}
          disabled={selectedWorkspaces.length === 0}
          options={folderOptions}
          selected={selectedFolders}
          onChange={setSelectedFolders}
        />
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void scan()}
          disabled={selectedWorkspaces.length === 0}
        >
          <Icon name="plus" size="sm" /> Add to index
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => void request("/index/repair", { method: "POST" }).then(() => status.refetch())}
        >
          Repair index
        </button>
      </div>

      {started ? (
        <div className="banner banner-teal" role="status">
          <span>
            <span aria-hidden="true">↺</span> Indexing started (job {started}). If it is interrupted it
            restarts from the last document, and nothing is indexed twice.
          </span>
        </div>
      ) : null}

      <div className="stat-row">
        <div className="stat"><span className="muted">Documents</span><strong>{data?.documents ?? 0}</strong></div>
        <div className="stat"><span className="muted">Chunks</span><strong>{data?.chunks ?? 0}</strong></div>
        <div className="stat"><span className="muted">Indexed</span><strong>{data?.by_status?.indexed ?? 0}</strong></div>
        <div className="stat"><span className="muted">Failed</span><strong>{data?.by_status?.failed ?? 0}</strong></div>
      </div>

      <ReadStateView
        state={state}
        errorTitle="Could not read the index"
        onRetry={() => void status.refetch()}
        empty={{ title: "No folders indexed yet", hint: "Add a folder to index." }}
      >
        {(page) => (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Workspace</th>
                <th scope="col">Chunks</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {page.documents_detail.map((doc) => (
                <tr key={doc.id}>
                  <th scope="row">{doc.path}</th>
                  <td className="muted">{doc.workspace}</td>
                  <td className="muted">{doc.chunks}</td>
                  <td>
                    <span className={`badge ${doc.status === "failed" ? "badge-p1" : "badge-ok"}`}>
                      <span aria-hidden="true">●</span> {doc.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ReadStateView>

      {failed.length > 0 ? (
        <details className="failed-list">
          <summary>Could not read ({failed.length})</summary>
          <ul>
            {failed.map((doc) => (
              <li key={doc.id}>
                {doc.path} — <span className="muted">{doc.error ?? "no reason recorded"}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </>
  );
}

function QualityPanel() {
  const contradictions = useQuery({
    queryKey: ["contradictions"],
    queryFn: () => request<{ items: Contradiction[]; count: number }>("/contradictions"),
  });

  const runs = useQuery({
    queryKey: ["eval-runs"],
    queryFn: () => request<{ items: EvalRun[]; count: number }>("/eval/runs"),
  });

  const [asked, setAsked] = useState<AskResponse | null>(null);
  const [question, setQuestion] = useState("");

  const ask = async () => {
    if (!question.trim()) return;
    setAsked(
      await request<AskResponse>("/knowledge/ask", {
        method: "POST",
        body: { question, conflicts: true },
      }),
    );
  };

  const items = contradictions.data?.items ?? [];
  const [chosen, setChosen] = useState<number | null>(null);
  const active = items.find((item) => item.id === chosen) ?? items[0];
  const series = (runs.data?.items ?? []).slice().reverse();
  const latest = series.at(-1);

  return (
    <>
      <section className="ask">
        <label htmlFor="ask-question">Ask your documents</label>
        <div className="ask-row">
          <input
            id="ask-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Who owns the Alpha rollback?"
          />
          <button type="button" className="btn btn-primary" onClick={() => void ask()}>
            Ask
          </button>
        </div>
        {asked ? (
          <div className="answer">
            <SafeMarkdown>{asked.reply}</SafeMarkdown>
            {asked.sources.length > 0 ? (
              <p className="answer-sources">
                Sources:{" "}
                {asked.sources.map((source, index) => (
                  <SourceChip key={index} index={index + 1} source={source} />
                ))}
              </p>
            ) : (
              <p className="muted">No sources were found for that question.</p>
            )}
          </div>
        ) : null}
      </section>

      <section className="contradictions">
        <h3>Contradictions</h3>
        {items.length === 0 ? (
          <p className="muted">No open contradictions.</p>
        ) : (
          <ul className="contradiction-list">
            {items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={chosen === item.id ? "contradiction-item active" : "contradiction-item"}
                  onClick={() => setChosen(item.id)}
                >
                  <strong>{item.question}</strong>
                  <span className="muted">{item.explanation}</span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {active ? (
          <Group orientation="horizontal" className="contradiction-group">
            <Panel>
              <div className="source-card">
                <p className="source-card-title">
                  <span aria-hidden="true">A</span> {active.document_a}
                </p>
                <p className="muted">chunk {active.chunk_a}</p>
              </div>
            </Panel>
            <Separator className="resize-handle" aria-label="Resize the source panes" />
            <Panel>
              <div className="source-card">
                <p className="source-card-title">
                  <span aria-hidden="true">B</span> {active.document_b}
                </p>
                <p className="muted">chunk {active.chunk_b}</p>
              </div>
            </Panel>
          </Group>
        ) : null}

        {active ? (
          <div className="contradiction-body">
            <p>
              <strong>{active.question}</strong>
            </p>
            <p className="muted">{active.explanation}</p>
            <p className="hint">
              Lumi does not pick one. It shows both and tells you which is newer. You decide.
            </p>
            <div className="editor-actions">
              <button
                type="button"
                className="btn"
                onClick={() =>
                  void request(`/contradictions/${active.id}/dismiss`, { method: "POST" }).then(() =>
                    contradictions.refetch(),
                  )
                }
              >
                Dismiss
              </button>
            </div>
          </div>
        ) : null}
      </section>

      <ChartFigure
        title="Retrieval quality over time"
        summary={
          latest
            ? `Recall ${latest.recall.toFixed(2)} over ${latest.questions} questions, run ${latest.id}.`
            : "No evaluation runs yet."
        }
      >
        <LineChart points={series.map((run) => run.recall)} label="Recall over runs" />
      </ChartFigure>

      {series.length > 0 ? (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Questions</th>
              <th scope="col">Recall</th>
              <th scope="col">MRR</th>
            </tr>
          </thead>
          <tbody>
            {series.map((run) => (
              <tr key={run.id}>
                <th scope="row">Run {run.id}</th>
                <td className="muted">{run.questions}</td>
                <td>{run.recall.toFixed(2)}</td>
                <td>{run.mrr.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </>
  );
}
