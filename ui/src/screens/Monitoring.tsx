// Monitoring · Cost Forecast & What-if Budget, and Quality, Crash Reports & Health.
// attachments/TRANSCRIPT.md section 10.
//
// A forecast is a range, not a promise: the chart shows a band, and the what-if
// answer is a likelihood rather than a number.
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ChartFigure } from "../components/ChartFigure";
import { money } from "./Cost";
import type { CostTotals } from "../lib/types";

/** The range a forecast would sit in, derived from what has actually been spent. */
export function forecast(spent: number, daysElapsed: number, daysInMonth: number) {
  const perDay = daysElapsed > 0 ? spent / daysElapsed : 0;
  const projected = perDay * daysInMonth;
  // A band of ±25%, which widens with fewer days of data.
  const uncertainty = daysElapsed >= 9 ? 0.25 : 0.4;
  return {
    projected,
    low: projected * (1 - uncertainty),
    high: projected * (1 + uncertainty),
    perDay,
    confident: daysElapsed >= 9,
  };
}

/** How many of ten plausible outcomes stay inside a budget. */
export function withinBudget(budget: number, low: number, high: number): number {
  if (budget >= high) return 10;
  if (budget <= low) return 0;
  return Math.round(((budget - low) / (high - low)) * 10);
}

export function MonitoringScreen() {
  const [budget, setBudget] = useState(40);

  const totals = useQuery({ queryKey: ["costs"], queryFn: () => request<CostTotals>("/costs") });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => request<{ status: string; app_version: string; api_version: string }>("/health"),
  });

  const spent = totals.data?.cost_usd ?? 0;
  const now = new Date();
  const daysElapsed = now.getDate();
  const daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();

  const model = useMemo(() => forecast(spent, daysElapsed, daysInMonth), [spent, daysElapsed, daysInMonth]);
  const safe = withinBudget(budget, model.low, model.high);

  // A band drawn as a shaded area behind the forecast line.
  const width = 320;
  const height = 96;
  const x = (value: number) => (value / Math.max(model.high, budget, 1)) * (width - 8) + 4;
  const bandTop = x(model.high);
  const bandBottom = x(model.low);

  return (
    <section className="monitoring">
      <header className="page-head">
        <div>
          <h2>Monitoring</h2>
          <p className="muted">Spend so far, and where it is heading.</p>
        </div>
      </header>

      <div className="stat-row">
        <div className="stat"><span className="muted">Spent</span><strong>{money(spent, 2)}</strong></div>
        <div className="stat"><span className="muted">Forecast</span><strong>{money(model.projected, 2)}</strong></div>
        <div className="stat"><span className="muted">Range</span><strong>{money(model.low, 0)}–{money(model.high, 0)}</strong></div>
        <div className="stat"><span className="muted">Budget</span><strong>{money(budget, 0)}</strong></div>
      </div>

      <ChartFigure
        title="Forecast for the month"
        summary={`Forecast ${money(model.projected, 2)}, likely between ${money(model.low, 2)} and ${money(
          model.high,
          2,
        )}. ${model.confident ? "Based on " + daysElapsed + " days." : "Fewer than nine days of data, so the range is wide."}`}
      >
        <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} aria-hidden="true">
          <rect
            x={Math.min(bandTop, bandBottom)}
            y={8}
            width={Math.abs(bandTop - bandBottom)}
            height={height - 16}
            fill="var(--teal)"
            fillOpacity="0.18"
            rx="4"
          />
          <line x1={x(spent)} y1={8} x2={x(spent)} y2={height - 8} stroke="var(--primary)" strokeWidth="2" />
          <line
            x1={x(model.projected)}
            y1={8}
            x2={x(model.projected)}
            y2={height - 8}
            stroke="var(--primary)"
            strokeWidth="2"
            strokeDasharray="4 4"
          />
          <line x1={x(budget)} y1={8} x2={x(budget)} y2={height - 8} stroke="var(--danger)" strokeWidth="1" />
        </svg>
      </ChartFigure>

      <section className="card">
        <h3>What if my budget were…</h3>
        <label htmlFor="budget-slider" className="visually-hidden">Budget</label>
        <input
          id="budget-slider"
          type="range"
          min={10}
          max={150}
          step={5}
          value={budget}
          onChange={(event) => setBudget(Number(event.target.value))}
        />
        <p>
          <strong>{money(budget, 0)}</strong> — you would stay within budget in{" "}
          <strong>
            {safe} of 10
          </strong>{" "}
          likely outcomes.
        </p>
        <p className="hint">
          The forecast is a range, not a promise. It uses your last {daysElapsed} days and gets better
          with more data.
        </p>
      </section>

      <section className="card">
        <h3>Health and recovery</h3>
        <ul className="health-list">
          <li>
            Backend{" "}
            <span className="badge badge-ok">
              <span aria-hidden="true">●</span> {health.data?.status === "ok" ? "Healthy" : "Unknown"}
            </span>
          </li>
          <li className="muted">Version {health.data?.app_version ?? "—"} · API {health.data?.api_version ?? "—"}</li>
        </ul>
        <label className="switch">
          <input type="checkbox" role="switch" aria-label="Send crash reports" />
          <span>Crash reports · Off · stays on this computer</span>
        </label>
        <p className="hint">
          If you turn it on, a report would contain the error type and the step that failed. No chat
          text, file names or personal details.
        </p>
      </section>
    </section>
  );
}
