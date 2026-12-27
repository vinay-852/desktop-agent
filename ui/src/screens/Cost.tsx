// Cost · Per Message, Fallbacks & Failures. attachments/TRANSCRIPT.md section 05.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DailyCostChart, buildDaily } from "../components/DailyCostChart";
import { withinBudget } from "./Monitoring";
import { request } from "../lib/api";
import { ChartFigure, RangeBar } from "../components/ChartFigure";
import { ReadStateView } from "../components/states/ReadStateView";
import type { CallRecord, CostTotals } from "../lib/types";

// Per-message costs are fractions of a cent: two decimals would show $0.00.
export function money(value: number, fractionDigits = 4): string {
  const max = Math.max(2, fractionDigits);
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: max,
  }).format(value);
}

export function tokens(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function CostScreen({ monitoring }: { monitoring?: React.ReactNode } = {}) {
  const totals = useQuery({ queryKey: ["costs"], queryFn: () => request<CostTotals>("/costs") });
  const calls = useQuery({
    queryKey: ["llm-calls"],
    queryFn: () => request<{ items: CallRecord[]; count: number }>("/llm/calls?limit=100"),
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
  // The chart is built from the real calls, so a quiet day shows as zero spend
  // rather than disappearing from the line.
  const daily = buildDaily(calls.data?.items ?? []);
  const [budget, setBudget] = useState(25);

  return (
    <section className="cost">
      <header className="page-head">
        <div>
          <h2>Usage &amp; cost</h2>
          <p className="muted">Everything the models cost, down to a single message.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => void calls.refetch()}>
            Refresh
          </button>
        </div>
      </header>
      {monitoring}

      <div className="stat-row">
        <div className="stat">
          <span className="muted">This month so far</span>
          <strong>{money(daily.spent, 2)}</strong>
          <span className="muted">{daily.daysOfData} day{daily.daysOfData === 1 ? "" : "s"} of data</span>
        </div>
        <div className="stat">
          <span className="muted">Forecast month end</span>
          <strong>{money(daily.projected, 2)}</strong>
          <span className="muted">
            range {money(daily.low, 0)}–{money(daily.high, 0)}
          </span>
        </div>
        <div className="stat">
          <span className="muted">Budget</span>
          <strong>{money(budget, 0)}</strong>
          <span className="muted">set by you</span>
        </div>
        <div className="stat">
          <span className="muted">{daily.projected > budget ? "Likely over" : "Room left"}</span>
          <strong>{money(Math.abs(daily.projected - budget), 2)}</strong>
          <span className="muted">{daily.projected > budget ? "against the forecast" : "under the forecast"}</span>
        </div>
      </div>

      <ChartFigure
        title="Daily cost with forecast"
        summary={`Spent ${money(daily.spent, 2)} over ${daily.daysOfData} day${daily.daysOfData === 1 ? "" : "s"}. Projected ${money(
          daily.projected,
          2,
        )}, likely between ${money(daily.low, 2)} and ${money(daily.high, 2)}. The dashed part is a projection, not actual spend.`}
      >
        <DailyCostChart points={daily.points} budget={budget} />
      </ChartFigure>

      <section className="card">
        <h3>What if my budget were…</h3>
        <label htmlFor="cost-budget" className="visually-hidden">Budget</label>
        <input
          id="cost-budget"
          type="range"
          min={1}
          max={100}
          step={1}
          value={budget}
          onChange={(event) => setBudget(Number(event.target.value))}
        />
        <p>
          <strong>{money(budget, 0)}</strong> — you would stay within budget in{" "}
          <strong>{withinBudget(budget, daily.low, daily.high)} of 10</strong> likely outcomes.
        </p>
        <p className="hint">
          The forecast is a range, not a promise. It uses your last {daily.daysOfData} days and gets
          better with more data.
        </p>
      </section>

      <ChartFigure
        title="Cost by model"
        summary={`${totals.data?.by_model.length ?? 0} models used, total ${money(totals.data?.cost_usd ?? 0, 4)}.`}
      >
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
