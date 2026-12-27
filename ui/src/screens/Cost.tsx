// Cost · Per Message, Fallbacks & Failures. attachments/TRANSCRIPT.md section 05.
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ChartFigure, LineChart, RangeBar } from "../components/ChartFigure";
import { ReadStateView } from "../components/states/ReadStateView";
import type { CallRecord, CostTotals } from "../lib/types";

// Per-message costs are fractions of a cent: two decimals would show $0.00.
export function money(value: number, fractionDigits = 4): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: fractionDigits,
  }).format(value);
}

export function tokens(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function CostScreen({ monitoring }: { monitoring?: React.ReactNode } = {}) {
  const totals = useQuery({ queryKey: ["costs"], queryFn: () => request<CostTotals>("/costs") });
  const calls = useQuery({
    queryKey: ["llm-calls"],
    queryFn: () => request<{ items: CallRecord[]; count: number }>("/llm/calls?limit=20"),
  });

  const data = calls.data;
  const state = calls.isPending || !data
    ? calls.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load costs." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: CallRecord[]; count: number } });

  const failed = calls.data?.items.filter((call) => call.status === "failed") ?? [];
  const perDay = (totals.data?.by_model ?? []).map((row) => row.cost_usd);

  return (
    <section className="cost">
      <header className="page-head">
        <div>
          <h2>Usage &amp; cost</h2>
          <p className="muted">Everything the models cost, down to a single message.</p>
        </div>
      </header>
      {monitoring}

      <div className="stat-row">
        <div className="stat">
          <span className="muted">Calls</span>
          <strong>{totals.data?.calls ?? 0}</strong>
        </div>
        <div className="stat">
          <span className="muted">Cost</span>
          <strong>{money(totals.data?.cost_usd ?? 0, 4)}</strong>
        </div>
        <div className="stat">
          <span className="muted">Tokens in</span>
          <strong>{tokens(totals.data?.tokens_in ?? 0)}</strong>
        </div>
        <div className="stat">
          <span className="muted">Failed tries</span>
          <strong>{totals.data?.failed ?? 0}</strong>
        </div>
      </div>

      <ChartFigure
        title="Cost by model"
        summary={`${totals.data?.by_model.length ?? 0} models used, total ${money(totals.data?.cost_usd ?? 0, 4)}.`}
      >
        <LineChart points={perDay.length ? perDay : [0]} label="Cost by model" />
        <div className="range-list">
          {(totals.data?.by_model ?? []).map((row) => (
            <RangeBar
              key={row.model}
              label={row.model}
              value={row.cost_usd}
              low={row.cost_usd * 0.9}
              high={row.cost_usd * 1.1}
            />
          ))}
        </div>
      </ChartFigure>

      <ReadStateView
        state={state}
        errorTitle="Could not load costs"
        onRetry={() => void calls.refetch()}
        empty={{ title: "No model calls yet", hint: "Costs appear here once a model answers." }}
      >
        {(page) => (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Model</th>
                <th scope="col">Status</th>
                <th scope="col">Tokens</th>
                <th scope="col">Cost</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((call) => (
                <tr key={call.id}>
                  <td className="muted">{new Date(call.created_at).toLocaleString()}</td>
                  <th scope="row">{call.model}</th>
                  <td>
                    <span className={`badge ${call.status === "failed" ? "badge-p1" : "badge-ok"}`}>
                      <span aria-hidden="true">●</span> {call.status}
                    </span>
                    {call.error ? <p className="field-error">{call.error}</p> : null}
                  </td>
                  <td className="muted">{tokens(call.tokens_in + call.tokens_out)}</td>
                  <td>{money(call.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ReadStateView>

      {failed.length > 0 ? (
        <div className="panel-bad" role="alert">
          <p>
            <strong>Some calls did not answer</strong>
          </p>
          <ol className="attempts">
            {failed.map((call) => (
              <li key={call.id}>
                <span className="badge badge-p1"><span aria-hidden="true">✗</span> {call.model}</span>{" "}
                <span className="muted">
                  {call.error_kind ?? "failed"}
                  {call.duration_ms ? ` · waited ${Math.round(call.duration_ms)} ms` : ""}
                </span>
              </li>
            ))}
          </ol>
          <p className="hint">Nothing was changed. The message is kept so you can send it again.</p>
        </div>
      ) : null}
    </section>
  );
}
