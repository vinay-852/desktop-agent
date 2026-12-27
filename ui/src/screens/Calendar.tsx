// Calendar · Week, Month, Day and List, with time zones and clock changes.
// attachments/TRANSCRIPT.md section 03.
//
// FullCalendar draws and navigates the grid. The backend still does the real work:
// it expands recurrence and reports clashes, so every chip is a backend occurrence
// and the grid never computes a repeat itself.
//
// Time zones: the backend returns `local_start`, the wall-clock time in the zone
// the user is viewing. FullCalendar runs in "UTC" mode, which means it does no
// zone conversion of its own, so it draws exactly those wall-clock times. The
// event's own zone is shown on the chip beside the viewing zone.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import interactionPlugin from "@fullcalendar/interaction";
import listPlugin from "@fullcalendar/list";
import type { DatesSetArg, EventClickArg, EventContentArg, EventDropArg } from "@fullcalendar/core";
import { TZDate } from "@date-fns/tz";
import { addDays } from "date-fns";
import { request } from "../lib/api";
import { Icon } from "../components/Icon";
import { EventEditor } from "./EventEditor";
import { bothZones, displayZone } from "../lib/datetime";
import type { CalendarWindow, Occurrence } from "../lib/types";

/** Strip the offset so FullCalendar treats the wall-clock time as floating. */
function floating(iso: string | null): string | undefined {
  return iso ? iso.replace(/(Z|[+-]\d{2}:\d{2})$/, "") : undefined;
}

/** "Now" as wall-clock time in the viewing zone, in the same floating form. */
function floatingNow(zone: string): Date {
  const now = new TZDate(Date.now(), zone);
  return new Date(
    Date.UTC(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), now.getMinutes(), now.getSeconds()),
  );
}

/** A floating FullCalendar date as a real instant in the viewing zone. */
function toInstant(floatingDate: Date, zone: string): Date {
  return new TZDate(
    floatingDate.getUTCFullYear(),
    floatingDate.getUTCMonth(),
    floatingDate.getUTCDate(),
    floatingDate.getUTCHours(),
    floatingDate.getUTCMinutes(),
    floatingDate.getUTCSeconds(),
    zone,
  );
}

export function CalendarScreen() {
  const zone = displayZone();
  const queryClient = useQueryClient();
  const calendarRef = useRef<FullCalendar | null>(null);

  const [range, setRange] = useState<{ start: string; end: string } | null>(null);
  const [creating, setCreating] = useState<{ start?: Date } | null>(null);
  const [selected, setSelected] = useState<Occurrence | null>(null);
  const [actionError, setActionError] = useState("");
  const [viewType, setViewType] = useState("timeGridWeek");

  const onDatesSet = useCallback((arg: DatesSetArg) => {
    setViewType(arg.view.type);
    // A day either side absorbs the gap between the floating grid and real instants,
    // so an event at the edge of the visible range is never missed.
    setRange({
      start: addDays(arg.start, -1).toISOString(),
      end: addDays(arg.end, 1).toISOString(),
    });
  }, []);

  const calendar = useQuery({
    queryKey: ["calendar", range?.start, range?.end, zone],
    enabled: range !== null,
    queryFn: () =>
      request<CalendarWindow>(
        `/calendar?start=${encodeURIComponent(range!.start)}&end=${encodeURIComponent(range!.end)}&tz=${encodeURIComponent(zone)}`,
      ),
  });

  const clashing = useMemo(() => {
    const ids = new Set<string>();
    for (const conflict of calendar.data?.conflicts ?? []) {
      ids.add(conflict.first);
      ids.add(conflict.second);
    }
    return ids;
  }, [calendar.data]);

  const events = useMemo(
    () =>
      (calendar.data?.items ?? []).map((occurrence) => ({
        id: `${occurrence.event_id}@${occurrence.start}`,
        title: occurrence.title,
        start: floating(occurrence.local_start),
        end: floating(occurrence.local_end),
        // A repeat is moved by editing the series, not by dragging one chip.
        startEditable: occurrence.series_id === null,
        durationEditable: occurrence.series_id === null,
        extendedProps: { occurrence },
      })),
    [calendar.data],
  );

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["calendar"] });

  // FullCalendar draws arrow icons in its toolbar with role="img" but no name;
  // they are decorative, so they are hidden from the accessibility tree.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      document.querySelectorAll(".fc .fc-icon").forEach((icon) => icon.setAttribute("aria-hidden", "true"));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [events]);

  const onEventClick = (arg: EventClickArg) => {
    arg.jsEvent.preventDefault();
    setSelected(arg.event.extendedProps.occurrence as Occurrence);
    setCreating(null);
  };

  const onEventDrop = async (arg: EventDropArg) => {
    const occurrence = arg.event.extendedProps.occurrence as Occurrence;
    setActionError("");
    try {
      // The write needs the record's version, so read it first.
      const current = await request<{ version: number }>(`/calendar/${occurrence.event_id}`);
      const start = toInstant(arg.event.start!, zone);
      const end = arg.event.end ? toInstant(arg.event.end, zone) : null;
      await request(`/calendar/${occurrence.event_id}`, {
        method: "PATCH",
        body: {
          starts_at: start.toISOString(),
          ...(end ? { ends_at: end.toISOString() } : {}),
          version: current.version,
        },
      });
      refresh();
    } catch (error) {
      arg.revert();
      setActionError((error as { message?: string }).message ?? "The event could not be moved.");
    }
  };

  const removeSelected = async (scope: "occurrence" | "series") => {
    if (!selected) return;
    setActionError("");
    try {
      if (scope === "occurrence") {
        await request(`/calendar/${selected.event_id}/exceptions`, {
          method: "POST",
          body: { original_start: selected.start, cancelled: true },
        });
      } else {
        await request(`/calendar/${selected.event_id}`, { method: "DELETE" });
      }
      setSelected(null);
      refresh();
    } catch (error) {
      setActionError((error as { message?: string }).message ?? "The event could not be removed.");
    }
  };

  const renderEvent = (arg: EventContentArg) => {
    const occurrence = arg.event.extendedProps.occurrence as Occurrence;
    const repeats = occurrence.series_id !== null;
    const clash = clashing.has(occurrence.event_id);
    return (
      <span className="fc-chip">
        <span className="fc-chip-time">{arg.timeText}</span>
        <span className="fc-chip-title">{occurrence.title}</span>
        <span className="fc-chip-zone">{bothZones(occurrence.start, occurrence.timezone)}</span>
        {repeats ? (
          <span className="fc-chip-flag">
            <Icon name="repeat" size="sm" /> Repeats
          </span>
        ) : null}
        {clash ? (
          <span className="fc-chip-flag fc-chip-clash">
            <Icon name="triangle-alert" size="sm" /> Clash
          </span>
        ) : null}
        {occurrence.is_exception ? <span className="fc-chip-flag">Moved</span> : null}
      </span>
    );
  };

  const loading = calendar.isFetching && !calendar.data;
  const total = calendar.data?.items.length ?? 0;

  return (
    <section className="calendar">
      <header className="page-head">
        <div>
          <h2>Calendar</h2>
          <p className="muted">
            <span className="badge badge-ok">
              <span aria-hidden="true">●</span> Shown in {zone}
            </span>{" "}
            {calendar.data && (calendar.data.conflicts?.length ?? 0) > 0 ? (
              <span className="badge badge-p2">
                <Icon name="triangle-alert" size="sm" /> {calendar.data.conflicts.length} clash
                {calendar.data.conflicts.length === 1 ? "" : "es"}
              </span>
            ) : null}
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-primary" onClick={() => setCreating({})}>
            <Icon name="plus" size="sm" /> New event
          </button>
        </div>
      </header>

      {calendar.isError ? (
        <div className="banner banner-red" role="alert">
          <Icon name="triangle-alert" size="md" />
          <span>Could not load the calendar. Nothing was changed.</span>
          <button type="button" className="btn" onClick={() => void calendar.refetch()}>
            <Icon name="refresh-cw" size="sm" /> Try again
          </button>
        </div>
      ) : null}
      {actionError ? (
        <div className="banner banner-red" role="alert">
          <Icon name="triangle-alert" size="md" />
          <span>{actionError}</span>
        </div>
      ) : null}

      <div className={creating || selected ? "calendar-body with-panel" : "calendar-body"}>
        <div className="calendar-grid" aria-busy={loading}>
          <FullCalendar
            ref={calendarRef}
            plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin, listPlugin]}
            initialView="timeGridWeek"
            // "UTC" here means "do no zone conversion": the events already carry
            // wall-clock times in the viewing zone.
            timeZone="UTC"
            now={() => floatingNow(zone)}
            firstDay={1}
            nowIndicator
            height={viewType.startsWith("timeGrid") ? 680 : "auto"}
            allDaySlot
            slotMinTime="06:00:00"
            slotMaxTime="23:00:00"
            scrollTime="08:00:00"
            expandRows
            dayMaxEvents={3}
            navLinks
            selectable
            editable
            eventStartEditable
            events={events}
            eventContent={renderEvent}
            eventDisplay="block"
            datesSet={onDatesSet}
            eventClick={onEventClick}
            eventDrop={onEventDrop}
            dateClick={(arg) => {
              // A click on a day or slot starts a new event there.
              const date = arg.date;
              const start = new Date(
                date.getUTCFullYear(),
                date.getUTCMonth(),
                date.getUTCDate(),
                arg.allDay ? 9 : date.getUTCHours(),
                arg.allDay ? 0 : date.getUTCMinutes(),
              );
              setSelected(null);
              setCreating({ start });
            }}
            headerToolbar={{
              left: "prev,next today",
              center: "title",
              right: "dayGridMonth,timeGridWeek,timeGridDay,listWeek",
            }}
            buttonText={{ today: "Today", month: "Month", week: "Week", day: "Day", list: "List" }}
            buttonHints={{
              prev: "Previous $0",
              next: "Next $0",
              today: "Go to $0",
            }}
            views={{ listWeek: { buttonText: "List" } }}
            noEventsContent="Nothing scheduled in this range."
          />
          {!loading && total === 0 && !calendar.isError ? (
            <p className="calendar-empty muted">
              Nothing scheduled here. Click a day, press New event, or ask Lumi.
            </p>
          ) : null}
        </div>

        {creating ? (
          <aside className="calendar-panel" aria-label="New event">
            <EventEditor
              initialStart={creating.start}
              onCancel={() => setCreating(null)}
              onCreated={() => {
                setCreating(null);
                refresh();
              }}
            />
          </aside>
        ) : null}

        {selected ? (
          <aside className="calendar-panel" aria-label="Event details">
            <div className="editor">
              <div className="editor-head">
                <h3>{selected.title}</h3>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => setSelected(null)}
                  aria-label="Close"
                >
                  <Icon name="x" size="sm" />
                </button>
              </div>
              <dl className="key-values">
                <dt>When</dt>
                <dd>{bothZones(selected.start, selected.timezone)}</dd>
                <dt>Date</dt>
                <dd>{new Date(selected.start).toLocaleDateString(undefined, { dateStyle: "full", timeZone: zone })}</dd>
                {selected.location ? (
                  <>
                    <dt>Where</dt>
                    <dd>{selected.location}</dd>
                  </>
                ) : null}
                <dt>Repeats</dt>
                <dd>{selected.series_id ? "Yes, part of a series" : "No"}</dd>
              </dl>
              <div className="editor-actions">
                {selected.series_id ? (
                  <>
                    <button type="button" className="btn" onClick={() => void removeSelected("occurrence")}>
                      Skip this one
                    </button>
                    <button type="button" className="btn btn-danger" onClick={() => void removeSelected("series")}>
                      Delete the series
                    </button>
                  </>
                ) : (
                  <button type="button" className="btn btn-danger" onClick={() => void removeSelected("series")}>
                    <Icon name="trash-2" size="sm" /> Delete event
                  </button>
                )}
              </div>
            </div>
          </aside>
        ) : null}
      </div>
    </section>
  );
}
