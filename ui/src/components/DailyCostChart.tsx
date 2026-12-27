// Daily spend with a forecast, drawn with Recharts.
//
// The design's chart is a line of daily cost with a dashed projected tail and a
// shaded band for the range, plus a budget line. The band is the honest part: a
// forecast from three days of data is a range, not a number.
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { addDays, format, startOfDay } from "date-fns";
import type { CallRecord } from "../lib/types";

export type DayPoint = {
  day: string;
  actual: number | null;
  projected: number | null;
  low: number | null;
  high: number | null;
};

/** Cost per day, plus a forecast to the end of the month. */
export function buildDaily(
  calls: CallRecord[],
  options: { now?: Date; budget?: number } = {},
): { points: DayPoint[]; spent: number; projected: number; low: number; high: number; daysOfData: number } {
  const now = options.now ?? new Date();
  const byDay = new Map<string, number>();
  for (const call of calls) {
    const key = format(startOfDay(new Date(call.created_at)), "yyyy-MM-dd");
    byDay.set(key, (byDay.get(key) ?? 0) + call.cost_usd);
  }

  const today = startOfDay(now);
  const monthStart = startOfDay(new Date(today.getFullYear(), today.getMonth(), 1));
  const monthEnd = startOfDay(new Date(today.getFullYear(), today.getMonth() + 1, 0));

  const points: DayPoint[] = [];
  let spent = 0;
  let daysOfData = 0;
  for (let day = monthStart; day <= today; day = addDays(day, 1)) {
    const key = format(day, "yyyy-MM-dd");
    const value = byDay.get(key) ?? 0;
    if (byDay.has(key)) daysOfData += 1;
    spent += value;
    points.push({ day: format(day, "d MMM"), actual: Number(value.toFixed(4)), projected: null, low: null, high: null });
  }

  const elapsed = points.length || 1;
  const perDay = spent / elapsed;
  const projected = perDay * (monthEnd.getDate());
  // Fewer days of data means a wider band; it narrows as the month fills in.
  const spread = elapsed >= 9 ? 0.25 : elapsed >= 5 ? 0.35 : 0.5;
  const low = projected * (1 - spread);
  const high = projected * (1 + spread);

  // The projected tail starts at the last actual point so the lines join.
  const last = points[points.length - 1];
  if (last) {
    last.projected = last.actual;
    last.low = last.actual;
    last.high = last.actual;
  }
  const remaining = monthEnd.getDate() - points.length;
  for (let index = 1; index <= remaining; index += 1) {
    const day = addDays(today, index);
    const fraction = index / Math.max(remaining, 1);
    points.push({
      day: format(day, "d MMM"),
      actual: null,
      projected: Number((last?.actual ?? 0 + perDay * fraction).toFixed(4)) || Number((perDay * fraction).toFixed(4)),
      low: Number((low * fraction).toFixed(4)),
      high: Number((high * fraction).toFixed(4)),
    });
  }

  return { points, spent, projected, low, high, daysOfData };
}

export function DailyCostChart({
  points,
  budget,
  height = 220,
}: {
  points: DayPoint[];
  budget?: number;
  height?: number;
}) {
  const money = (value: number) => `$${value.toFixed(value < 1 ? 3 : 2)}`;
  return (
    <div style={{ width: "100%", height }} aria-hidden="true">
      <ResponsiveContainer>
        <ComposedChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis
            dataKey="day"
            tick={{ fontSize: 11, fill: "var(--text-2)" }}
            tickLine={false}
            axisLine={{ stroke: "var(--border)" }}
            interval="preserveStartEnd"
            minTickGap={24}
          />
          <YAxis
            tick={{ fontSize: 11, fill: "var(--text-2)" }}
            tickLine={false}
            axisLine={false}
            width={54}
            tickFormatter={(value: number) => money(value)}
          />
          <Tooltip
            contentStyle={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, fontSize: 12 }}
            formatter={(value, name) => [money(Number(value ?? 0)), String(name ?? "")]}
          />
          {/* The shaded band is the range the forecast sits in. */}
          <Area dataKey="high" stroke="none" fill="var(--teal)" fillOpacity={0.12} name="Likely high" isAnimationActive={false} />
          <Area dataKey="low" stroke="none" fill="var(--surface)" fillOpacity={1} name="Likely low" isAnimationActive={false} />
          <Line
            dataKey="actual"
            stroke="var(--primary)"
            strokeWidth={2}
            dot={{ r: 2 }}
            name="Spent"
            connectNulls
            isAnimationActive={false}
          />
          <Line
            dataKey="projected"
            stroke="var(--primary)"
            strokeWidth={2}
            strokeDasharray="5 4"
            dot={false}
            name="Projected"
            connectNulls
            isAnimationActive={false}
          />
          {budget !== undefined && budget > 0 ? (
            <ReferenceLine y={budget} stroke="var(--danger)" strokeDasharray="3 3" label={{ value: "Budget", fontSize: 11, fill: "var(--danger)", position: "insideTopRight" }} />
          ) : null}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
