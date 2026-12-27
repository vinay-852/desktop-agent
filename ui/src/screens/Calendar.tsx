// Calendar · Week View, Month, Time Zones & Clock Changes.
// attachments/TRANSCRIPT.md section 03.
//
// The backend expands recurrence and reports clashes, so this is a renderer:
// every chip shows the event's own zone beside the display zone, and a clash is
// marked with an icon and a word, never colour alone.
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import { bothZones, dayKey, displayZone, hourOf, weekDays, windowFor } from "../lib/datetime";
import type { CalendarWindow, Occurrence } from "../lib/types";

const HOURS = Array.from({ length: 10 }, (_, i) => i + 8); // 08:00 – 17:00

function clashesWith(occurrence: Occurrence, window: CalendarWindow): boolean {
  return window.conflicts.some((c) => c.first === occurrence.event_id || c.second === occurrence.event_id);
}

export function CalendarScreen() {
  const [view, setView] = useState<"week" | "month">("week");
  const [anchor] = useState(() => new Date());
  const zone = displayZone();
  const days = useMemo(() => weekDays(anchor, zone), [anchor, zone]);
  const range = useMemo(() => windowFor(days, zone), [days, zone]);

  const calendar = useQuery({
    queryKey: ["calendar", range.start, range.end, zone],
    queryFn: () =>
      request<CalendarWindow>(
        `/calendar?start=${encodeURIComponent(range.start)}&end=${encodeURIComponent(range.end)}&tz=${encodeURIComponent(zone)}`,
      ),
  });

  const data = calendar.data;
  const state =
    calendar.isPending || !data
      ? calendar.isError
        ? ({ status: "error", error: { code: "error", message: "Could not load the calendar." } } as const)
        : ({ status: "loading" } as const)
      : data.items.length === 0
        ? ({ status: "empty" } as const)
        : ({ status: "ready", data } as const as { status: "ready"; data: CalendarWindow });

  return (
    <section className="calendar">
      <header className="page-head">
        <div>
          <h2>Calendar</h2>
          <p className="muted">
            Week of {days[0]} · <span className="badge badge-ok"><span aria-hidden="true">●</span> Shown in {zone}</span>
          </p>
        </div>
        <div className="page-actions">
          <div className="segmented" role="radiogroup" aria-label="View">
            {(["week", "month"] as const).map((option) => (
              <button
                key={option}
                type="button"
                role="radio"
                aria-checked={view === option}
                className={view === option ? "segmented-item active" : "segmented-item"}
                onClick={() => setView(option)}
              >
                {option === "week" ? "Week" : "Month"}
              </button>
            ))}
          </div>
        </div>
      </header>

      <ReadStateView
        state={state}
        errorTitle="Could not load the calendar"
        onRetry={() => void calendar.refetch()}
        empty={{ title: "Nothing scheduled", hint: "This week is clear." }}
      >
        {(data) =>
          view === "week" ? (
            <WeekGrid days={days} window={data} zone={zone} />
          ) : (
            <MonthGrid days={days} window={data} zone={zone} />
          )
        }
      </ReadStateView>
    </section>
  );
}

function EventChip({
  occurrence,
  window,
  zone,
  compact = false,
}: {
  occurrence: Occurrence;
  window: CalendarWindow;
  zone: string;
  compact?: boolean;
}) {
  const clash = clashesWith(occurrence, window);
  const repeats = occurrence.series_id !== null;
  return (
    <div className={clash ? "event event-clash" : "event"} title={bothZones(occurrence.start, occurrence.timezone)}>
      <span className="event-title">{occurrence.title}</span>
      {!compact ? <span className="event-time">{bothZones(occurrence.start, occurrence.timezone)}</span> : null}
      {repeats ? (
        <span className="event-tag">
          <span aria-hidden="true">↻</span> repeats
        </span>
      ) : null}
      {clash ? (
        <span className="event-tag event-tag-warn">
          <span aria-hidden="true">⚠</span> clash
        </span>
      ) : null}
      {occurrence.is_exception ? (
        <span className="event-tag">
          <span aria-hidden="true">•</span> moved
        </span>
      ) : null}
      <span className="visually-hidden"> in {occurrence.timezone}</span>
    </div>
  );
}

function WeekGrid({ days, window, zone }: { days: string[]; window: CalendarWindow; zone: string }) {
  const byDay = new Map<string, Occurrence[]>();
  for (const occurrence of window.items) {
    const key = dayKey(occurrence.start, zone);
    byDay.set(key, [...(byDay.get(key) ?? []), occurrence]);
  }

  return (
    <div className="week" role="grid" aria-label="Week view">
      <div className="week-head" role="row">
        <div className="week-gutter" aria-hidden="true" />
        {days.map((day) => (
          <div className="week-col-head" role="columnheader" key={day}>
            {new Date(`${day}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}
          </div>
        ))}
      </div>
      <div className="week-body" role="row">
        <div className="week-gutter" aria-hidden="true">
          {HOURS.map((hour) => (
            <div className="hour-label" key={hour}>
              {String(hour).padStart(2, "0")}:00
            </div>
          ))}
        </div>
        {days.map((day) => (
          <div className="week-col" role="gridcell" key={day}>
            {HOURS.map((hour) => (
              <div className="hour-cell" key={hour}>
                {(byDay.get(day) ?? [])
                  .filter((occurrence) => hourOf(occurrence.start, zone) === hour)
                  .map((occurrence) => (
                    <EventChip
                      key={`${occurrence.event_id}-${occurrence.start}`}
                      occurrence={occurrence}
                      window={window}
                      zone={zone}
                    />
                  ))}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function MonthGrid({ days, window, zone }: { days: string[]; window: CalendarWindow; zone: string }) {
  return (
    <div className="month" role="grid" aria-label="Month view">
      {days.map((day) => {
        const items = window.items.filter((occurrence) => dayKey(occurrence.start, zone) === day);
        return (
          <div className="month-day" role="gridcell" key={day}>
            <span className="month-day-label">
              {new Date(`${day}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}
            </span>
            {items.map((occurrence) => (
              <EventChip
                key={`${occurrence.event_id}-${occurrence.start}`}
                occurrence={occurrence}
                window={window}
                zone={zone}
                compact
              />
            ))}
          </div>
        );
      })}
    </div>
  );
}
