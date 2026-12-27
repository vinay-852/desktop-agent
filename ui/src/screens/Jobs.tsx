// Jobs · Queue, Retries & Limits, and Reminders, Briefing & Uploads.
// attachments/TRANSCRIPT.md section 04.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import type { Job, QueueState } from "../lib/types";

const STATUS_LABEL: Record<string, string> = {
  queued: "Waiting",
  running: "Running",
  succeeded: "Finished",
  failed: "Failed",
  dead: "Gave up",
  cancelled: "Cancelled",
};

export function JobsScreen({ uploads }: { uploads?: React.ReactNode } = {}) {
  const [tab, setTab] = useState<string>("");

  const queue = useQuery({
    queryKey: ["queue"],
    queryFn: () => request<QueueState>("/queue"),
    refetchInterval: 2000,
  });

  const jobs = useQuery({
    queryKey: ["jobs", tab],
    queryFn: () => request<{ items: Job[]; count: number }>(`/jobs${tab ? `?status=${tab}` : ""}`),
    refetchInterval: 2000,
  });

  const data = jobs.data;
  const state = jobs.isPending || !data
    ? jobs.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load the queue." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: Job[]; count: number } });

  return (
    <section className="jobs">
      <header className="page-head">
        <div>
          <h2>Jobs</h2>
          <p className="muted">Background work. You can keep using Lumi while it runs.</p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() =>
              void request(`/queue/${queue.data?.paused ? "resume" : "pause"}`, { method: "POST" })
                .then(() => queue.refetch())
            }
          >
            {queue.data?.paused ? "Resume new jobs" : "Pause new jobs"}
          </button>
        </div>
      </header>

      <div className="stat-row">
        <Stat label="Running" value={queue.data?.counts.running ?? 0} />
        <Stat label="Waiting" value={queue.data?.counts.queued ?? 0} />
        <Stat label="Failed" value={(queue.data?.counts.failed ?? 0) + (queue.data?.counts.dead ?? 0)} />
        <Stat label="Finished" value={queue.data?.counts.succeeded ?? 0} />
      </div>

      <div className="segmented" role="radiogroup" aria-label="Filter jobs">
        {[
          ["", "All"],
          ["queued", "Waiting"],
          ["running", "Running"],
          ["failed", "Failed"],
          ["succeeded", "Finished"],
          ["dead", "Gave up"],
        ].map(([value, label]) => (
          // value is typed as string, never undefined
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={tab === value}
            className={tab === value ? "segmented-item active" : "segmented-item"}
            onClick={() => setTab(value ?? "")}
          >
            {label}
          </button>
        ))}
      </div>

      {uploads}

      <ReadStateView
        state={state}
        errorTitle="Could not load the queue"
        onRetry={() => void jobs.refetch()}
        empty={{ title: "Nothing in the queue", hint: "Jobs appear here while they run." }}
      >
        {(page) => (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Job</th>
                <th scope="col">Kind</th>
                <th scope="col">Status</th>
                <th scope="col">Progress</th>
                <th scope="col">Tries</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((job) => (
                <tr key={job.id}>
                  <th scope="row">{job.id}</th>
                  <td className="muted">{job.kind}</td>
                  <td>
                    <span className={`badge ${job.status === "failed" ? "badge-p1" : "badge-p3"}`}>
                      <span aria-hidden="true">●</span> {STATUS_LABEL[job.status] ?? job.status}
                    </span>
                    {job.error ? <p className="field-error">{job.error}</p> : null}
                  </td>
                  <td>
                    <progress
                      value={Math.round(job.progress * 100)}
                      max={100}
                      aria-label={`${job.id} progress`}
                    >
                      {Math.round(job.progress * 100)}%
                    </progress>
                  </td>
                  <td className="muted">
                    {job.attempts} of {job.max_attempts}
                  </td>
                  <td>
                    {job.status === "failed" ? (
                      <button
                        type="button"
                        className="btn"
                        onClick={() =>
                          void request(`/jobs/${job.id}/retry`, { method: "POST" }).then(() =>
                            jobs.refetch(),
                          )
                        }
                      >
                        Retry
                      </button>
                    ) : job.status === "running" || job.status === "queued" ? (
                      <button
                        type="button"
                        className="btn"
                        onClick={() =>
                          void request(`/jobs/${job.id}/cancel`, { method: "POST" }).then(() =>
                            jobs.refetch(),
                          )
                        }
                      >
                        Cancel
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ReadStateView>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="stat">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
