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
import { SourceChip } from "../components/SourceChip";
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
  const [workspace, setWorkspace] = useState("");
  const [started, setStarted] = useState<string | null>(null);

  const status = useQuery({
    queryKey: ["index", workspace],
    queryFn: () => request<IndexStatus>(`/index${workspace ? `?workspace=${workspace}` : ""}`),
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
    const started = await request<{ job_id: string }>("/index/scan", {
      method: "POST",
      body: { workspace: workspace || "workspace", path: "" },
    });
    setStarted(started.job_id);
    await status.refetch();
  };

  const failed = (data?.documents_detail ?? []).filter((doc) => doc.status === "failed" || doc.error);

  return (
    <>
      <div className="index-actions">
        <label className="field-inline">
          Workspace
          <input value={workspace} placeholder="all" onChange={(event) => setWorkspace(event.target.value)} />
        </label>
        <button type="button" className="btn btn-primary" onClick={() => void scan()}>
          Index folder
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
          <Group orientation="horizontal" className="contradiction-group">
            <Panel>
              <div className="source-card">
                <p className="source-card-title">
                  <span aria-hidden="true">A</span> {items[0]!.document_a}
                </p>
                <p className="muted">chunk {items[0]!.chunk_a}</p>
              </div>
            </Panel>
            <Separator className="resize-handle" aria-label="Resize the source panes" />
            <Panel>
              <div className="source-card">
                <p className="source-card-title">
                  <span aria-hidden="true">B</span> {items[0]!.document_b}
                </p>
                <p className="muted">chunk {items[0]!.chunk_b}</p>
              </div>
            </Panel>
          </Group>
        )}

        {items.length > 0 ? (
          <div className="contradiction-body">
            <p>
              <strong>{items[0]!.question}</strong>
            </p>
            <p className="muted">{items[0]!.explanation}</p>
            <p className="hint">
              Lumi does not pick one. It shows both and tells you which is newer. You decide.
            </p>
            <div className="editor-actions">
              <button
                type="button"
                className="btn"
                onClick={() =>
                  void request(`/contradictions/${items[0]!.id}/dismiss`, { method: "POST" }).then(() =>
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
