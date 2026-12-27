// Safety · Audit Log & Verify. attachments/TRANSCRIPT.md section 08.
//
// Verification covers the whole chain, not the loaded page, so the banner is
// independent of what is rendered.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import type { AuditEntry, AuditVerify } from "../lib/types";

export function AuditScreen() {
  const [filter, setFilter] = useState("");

  const entries = useQuery({
    queryKey: ["audit", filter],
    queryFn: () =>
      request<{ items: AuditEntry[]; count: number }>(`/audit${filter ? `?action=${filter}` : ""}`),
  });

  const verify = useQuery({
    queryKey: ["audit-verify"],
    queryFn: () => request<AuditVerify>("/audit/verify"),
  });

  const data = entries.data;
  const state = entries.isPending || !data
    ? entries.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load the audit log." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: AuditEntry[]; count: number } });

  return (
    <section className="audit">
      <header className="page-head">
        <div>
          <h2>Audit log</h2>
          <p className="muted">Everything the assistants did, and why it was allowed.</p>
        </div>
        <button type="button" className="btn" onClick={() => void verify.refetch()}>
          Verify log
        </button>
      </header>

      {verify.data ? (
        verify.data.entries === 0 ? (
          <div className="banner banner-amber" role="status">
            <span>
              <span aria-hidden="true">⚠</span> Nothing to verify — the log is empty, so this is not
              proof of anything.
            </span>
          </div>
        ) : verify.data.valid ? (
          <div className="banner banner-teal" role="status">
            <span>
              <span aria-hidden="true">✓</span> Verified — {verify.data.entries} entries checked. No
              change found.
            </span>
          </div>
        ) : (
          <div className="banner banner-rose" role="alert">
            <span>
              <span aria-hidden="true">⚠</span> Problem found — entry {verify.data.broken_at} was
              changed after it was written
              {verify.data.reason ? ` (${verify.data.reason})` : ""}.
            </span>
          </div>
        )
      ) : null}

      <label className="field-inline">
        Action
        <input value={filter} placeholder="all" onChange={(event) => setFilter(event.target.value)} />
      </label>

      <ReadStateView
        state={state}
        errorTitle="Could not load the audit log"
        onRetry={() => void entries.refetch()}
        empty={{ title: "Nothing recorded yet", hint: "Actions appear here as they happen." }}
      >
        {(page) => (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Actor</th>
                <th scope="col">Action</th>
                <th scope="col">Target</th>
                <th scope="col">Outcome</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((entry) => (
                <tr key={entry.id}>
                  <td className="muted">{new Date(entry.at).toLocaleString()}</td>
                  <td>{entry.actor}</td>
                  <th scope="row">{entry.action}</th>
                  <td className="muted">{entry.target || "—"}</td>
                  <td>
                    <span className={`badge ${entry.outcome === "ok" ? "badge-ok" : "badge-p1"}`}>
                      <span aria-hidden="true">●</span> {entry.outcome}
                    </span>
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
