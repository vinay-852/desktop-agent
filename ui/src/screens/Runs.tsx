// Runs · Timeline, Resume, Replay & Branch, and Runs · Compare Replays.
// attachments/TRANSCRIPT.md section 07.
//
// A run is an ordered list of steps, not a graph: parallel steps render side by
// side on one row and a failure stays local to its step.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import type { RunCompare, WorkflowRun, WorkflowStep } from "../lib/types";

const STATUS_WORD: Record<string, string> = {
  succeeded: "Done",
  failed: "Failed",
  running: "Running",
  paused: "Paused",
  cancelled: "Cancelled",
  partial: "Partly failed",
  ok: "Done",
  error: "Failed",
  skipped: "Skipped",
};

export function RunsScreen() {
  const [selected, setSelected] = useState<string | null>(null);

  const runs = useQuery({
    queryKey: ["workflow-runs"],
    queryFn: () => request<{ items: WorkflowRun[]; count: number }>("/workflows/runs?limit=50"),
  });

  const data = runs.data;
  const state = runs.isPending || !data
    ? runs.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load runs." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: WorkflowRun[]; count: number } });

  return (
    <section className="runs">
      <header className="page-head">
        <div>
          <h2>Runs</h2>
          <p className="muted">Every step, and what happened when one failed.</p>
        </div>
      </header>

      <div className="runs-body">
        <ReadStateView
          state={state}
          errorTitle="Could not load runs"
          onRetry={() => void runs.refetch()}
          empty={{ title: "No runs yet", hint: "Workflow runs appear here." }}
        >
          {(page) => (
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Status</th>
                  <th scope="col">Started</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((run) => (
                  <tr key={run.id} className={selected === run.id ? "row-selected" : undefined}>
                    <th scope="row">
                      <button type="button" className="link" onClick={() => setSelected(run.id)}>
                        {run.id}
                      </button>
                    </th>
                    <td className="muted">{run.kind}</td>
                    <td>
                      <span className={`badge ${run.status === "failed" || run.partial ? "badge-p1" : "badge-ok"}`}>
                        <span aria-hidden="true">●</span>{" "}
                        {run.partial ? "Partly failed" : STATUS_WORD[run.status] ?? run.status}
                      </span>
                    </td>
                    <td className="muted">{new Date(run.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </ReadStateView>

        {selected ? <RunDetail runId={selected} onClose={() => setSelected(null)} /> : null}
      </div>
    </section>
  );
}

function RunDetail({ runId, onClose }: { runId: string; onClose: () => void }) {
  const [compareWith, setCompareWith] = useState("");
  const detail = useQuery({
    queryKey: ["workflow-run", runId],
    queryFn: () => request<{ run: WorkflowRun; steps: WorkflowStep[] }>(`/workflows/runs/${runId}`),
  });

  const compare = useQuery({
    queryKey: ["workflow-compare", runId, compareWith],
    queryFn: () => request<RunCompare>(`/workflows/runs/${runId}/compare?with=${compareWith}`),
    enabled: compareWith.length > 0,
  });

  const act = async (action: "resume" | "replay" | "branch" | "pause") => {
    await request(`/workflows/runs/${runId}/${action}`, {
      method: "POST",
      body: action === "branch" ? { step: 1 } : {},
    });
    await detail.refetch();
  };

  if (detail.isPending) return <aside className="editor">Loading run…</aside>;
  if (detail.isError) return <aside className="editor">Could not load this run.</aside>;

  const { run, steps } = detail.data;

  return (
    <aside className="editor run-detail" aria-label={`Run ${runId}`}>
      <div className="editor-head">
        <h3>{run.id}</h3>
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          Close
        </button>
      </div>

      <p className="muted">
        {run.kind} · {STATUS_WORD[run.status] ?? run.status}
        {run.partial ? " · partly failed" : ""}
      </p>
      {run.error ? <p className="field-error">{run.error}</p> : null}

      <ol className="steps">
        {steps.map((step) => (
          <li key={step.id} className={`step step-${step.status}`}>
            <span className="step-icon" aria-hidden="true">
              {step.status === "error" || step.status === "failed" ? "✗" : "✓"}
            </span>
            <span className="step-name">{step.node}</span>
            <span className="badge badge-p3">
              <span aria-hidden="true">●</span> {STATUS_WORD[step.status] ?? step.status}
            </span>
            {step.error ? <span className="field-error">{step.error}</span> : null}
          </li>
        ))}
      </ol>

      <p className="hint">
        Parallel steps share a row. A failed step does not hide the ones that worked.
      </p>

      <div className="editor-actions">
        <button type="button" className="btn" onClick={() => void act("resume")}>Resume from here</button>
        <button type="button" className="btn" onClick={() => void act("replay")}>Replay run</button>
        <button type="button" className="btn" onClick={() => void act("branch")}>Branch with changes</button>
      </div>

      <label htmlFor="compare-with">Compare with another run</label>
      <input
        id="compare-with"
        value={compareWith}
        placeholder="run id"
        onChange={(event) => setCompareWith(event.target.value)}
      />

      {compare.data ? (
        <div className="compare">
          <p className="muted">
            {`${compare.data.left.id} vs ${compare.data.right.id} · ${compare.data.differing_keys.length} differing ${
              compare.data.differing_keys.length === 1 ? "key" : "keys"
            }`}
          </p>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Key</th>
                <th scope="col">{compare.data.left.id}</th>
                <th scope="col">{compare.data.right.id}</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {compare.data.differing_keys.map((key) => (
                <tr key={key}>
                  <th scope="row">{key}</th>
                  <td className="muted">{JSON.stringify(compare.data.left.result[key])}</td>
                  <td className="muted">{JSON.stringify(compare.data.right.result[key])}</td>
                  <td>
                    <span className="badge badge-p2">
                      <span aria-hidden="true">●</span> Changed
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </aside>
  );
}
