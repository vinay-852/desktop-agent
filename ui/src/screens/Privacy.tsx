// Safety · Privacy, Alerts, Export & Erase. attachments/TRANSCRIPT.md section 08.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import type { Alert, DataSummary } from "../lib/types";

// The backend requires this exact phrase; the button stays disabled until it
// matches, and closing the dialog does nothing to the data.
export const CONFIRM_PHRASE = "DELETE EVERYTHING";

export function PrivacyScreen() {
  const [confirmText, setConfirmText] = useState("");
  const [erasing, setErasing] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  const alerts = useQuery({
    queryKey: ["alerts"],
    queryFn: () => request<{ items: Alert[]; count: number }>("/alerts"),
  });

  const summary = useQuery({ queryKey: ["data-summary"], queryFn: () => request<DataSummary>("/data/summary") });

  const exportData = async () => {
    const data = await request<Record<string, unknown>>("/data/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "lumi-export.json";
    link.click();
    URL.revokeObjectURL(url);
  };

  const erase = async () => {
    setErasing(true);
    try {
      const outcome = await request<Record<string, unknown>>("/data/delete", {
        method: "POST",
        body: { confirm: confirmText },
      });
      setResult(`Erased. ${JSON.stringify(outcome)}`);
      setConfirmText("");
    } finally {
      setErasing(false);
    }
  };

  const alertItems = alerts.data?.items ?? [];
  const state = alerts.isPending
    ? ({ status: "loading" } as const)
    : alertItems.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data: { items: alertItems } } as const as { status: "ready"; data: { items: Alert[] } });

  return (
    <section className="privacy">
      <header className="page-head">
        <div>
          <h2>Privacy &amp; control</h2>
          <p className="muted">Hidden details, alerts, and your data.</p>
        </div>
      </header>

      <div className="privacy-grid">
        <section className="card">
          <h3>What left your computer</h3>
          <p className="muted">
            Personal details are replaced before a model call, and put back in the answer on your
            screen.
          </p>
          <div className="redaction">
            <div>
              <p className="redaction-label">Example you write</p>
              <p>
                Ask <strong>Person 1</strong> to send the contract to <strong>Email 1</strong> and
                call <strong>Phone 1</strong>.
              </p>
            </div>
            <div>
              <p className="redaction-label">The model saw</p>
              <p>
                Ask <Token>PERSON_1</Token> to send the contract to <Token>EMAIL_1</Token> and call{" "}
                <Token>PHONE_1</Token>.
              </p>
            </div>
          </div>
          <p className="hint">
            This is an illustration of the mechanism, not your own data. The real substitutions
            happen inside the backend before a model call.
          </p>
        </section>

        <section className="card">
          <h3>Alerts</h3>
          <ReadStateView
            state={state}
            errorTitle="Could not load alerts"
            onRetry={() => void alerts.refetch()}
            empty={{ title: "No open alerts", hint: "Spend and file-access alerts appear here." }}
          >
            {(page) => (
              <ul className="alert-list">
                {page.items.map((alert) => (
                  <li key={alert.id}>
                    <span className="badge badge-p2">
                      <span aria-hidden="true">⚠</span> {alert.kind}
                    </span>{" "}
                    <span>{alert.message}</span>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() =>
                        void request(`/alerts/${alert.id}/ack`, { method: "POST" }).then(() =>
                          alerts.refetch(),
                        )
                      }
                    >
                      Acknowledge
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </ReadStateView>
        </section>

        <section className="card">
          <h3>Take my data with me</h3>
          <p className="muted">Download everything Lumi stores as one file you can restore elsewhere.</p>
          <button type="button" className="btn" onClick={() => void exportData()}>
            Export my data
          </button>
        </section>

        <section className="card card-danger">
          <h3>Erase my data</h3>
          <p className="muted">Removes all records, memory, indexes and logs. This cannot be undone.</p>
          {typeof summary.data === "object" && summary.data ? (
            <ul className="muted summary-list">
              {Object.entries(summary.data)
                .filter(([, value]) => typeof value === "number")
                .slice(0, 6)
                .map(([key, value]) => (
                  <li key={key}>
                    {key}: {String(value)}
                  </li>
                ))}
            </ul>
          ) : null}

          <label htmlFor="erase-confirm">
            Type <code>{CONFIRM_PHRASE}</code> to confirm
          </label>
          <input
            id="erase-confirm"
            value={confirmText}
            onChange={(event) => setConfirmText(event.target.value)}
            autoComplete="off"
          />
          <button
            type="button"
            className="btn btn-danger"
            disabled={confirmText !== CONFIRM_PHRASE || erasing}
            onClick={() => void erase()}
          >
            Erase everything
          </button>
          <p className="hint">
            The button stays off until the phrase is typed exactly. Closing the page or pressing Esc
            does nothing to the data.
          </p>
          {result ? (
            <p className="save-ok" role="status">
              {result}
            </p>
          ) : null}
        </section>
      </div>
    </section>
  );
}

function Token({ children }: { children: string }) {
  return (
    <span className="pii-token">
      {children}
      <span className="visually-hidden"> (hidden personal detail)</span>
    </span>
  );
}
