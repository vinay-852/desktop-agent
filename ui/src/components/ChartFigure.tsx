// Every chart carries a title, labelled axes and a text summary, and the summary
// is the accessible representation: a chart alone is not readable.
// attachments/TRANSCRIPT.md "Organism · Calendar Chips & Charts".
import type { ReactNode } from "react";

export function ChartFigure({
  title,
  summary,
  children,
}: {
  title: string;
  summary: string;
  children: ReactNode;
}) {
  return (
    <figure className="chart" role="group" aria-label={title}>
      <figcaption>
        <strong>{title}</strong>
        <span className="muted">{summary}</span>
      </figcaption>
      <div className="chart-body" aria-hidden="true">
        {children}
      </div>
      <p className="visually-hidden">{summary}</p>
    </figure>
  );
}

/** A hand-drawn line, because the shapes here are a few points. */
export function LineChart({
  points,
  max,
  forecastFrom,
  label,
}: {
  points: number[];
  max?: number;
  forecastFrom?: number;
  label: string;
}) {
  if (points.length === 0) return <p className="muted">No data yet.</p>;
  const top = max ?? Math.max(...points, 1);
  const width = 320;
  const height = 96;
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const toXY = (value: number, index: number) => [
    index * step,
    height - (value / top) * (height - 8) - 4,
  ] as const;

  const solid = forecastFrom === undefined ? points : points.slice(0, forecastFrom + 1);
  const path = solid.map((value, index) => toXY(value, index)).map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const dashed = forecastFrom === undefined ? "" : points.slice(forecastFrom).map((value, i) => toXY(value, i + forecastFrom)).map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

  return (
    <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} aria-hidden="true" focusable="false">
      <title>{label}</title>
      <line x1="0" y1={height - 4} x2={width} y2={height - 4} stroke="currentColor" strokeOpacity="0.2" />
      <path d={path} fill="none" stroke="var(--primary)" strokeWidth="2" />
      {dashed ? <path d={dashed} fill="none" stroke="var(--primary)" strokeWidth="2" strokeDasharray="4 4" /> : null}
    </svg>
  );
}

/** A point with a likely range, which no chart library draws natively. */
export function RangeBar({ label, value, low, high }: { label: string; value: number; low: number; high: number }) {
  const scale = (n: number) => `${Math.max(0, Math.min(1, n)) * 100}%`;
  return (
    <div className="range-row">
      <span className="range-label">{label}</span>
      <div className="range-track">
        <span className="range-band" style={{ left: scale(low), width: `calc(${scale(high)} - ${scale(low)})` }} />
        <span className="range-dot" style={{ left: scale(value) }} />
      </div>
      <span className="range-value">{value.toFixed(2)}</span>
    </div>
  );
}
