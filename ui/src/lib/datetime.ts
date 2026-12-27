// Time-zone aware display, built on date-fns v4 and its time-zone companion
// rather than hand-rolled Intl arithmetic.
//
// date-fns gives the week start, ISO parsing and formatting; @date-fns/tz gives
// a real ZonedDate so "15:00 IST · 10:30 CET" stays correct across a clock
// change instead of depending on the machine's local time.
import { addDays, endOfDay, format, startOfDay, startOfWeek } from "date-fns";
import { TZDate } from "@date-fns/tz";

export function displayZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

/** A Date pinned to a zone, so formatting cannot silently use the local one. */
function zoned(iso: string, zone: string): TZDate {
  return TZDate.tz(zone, new Date(iso).getTime());
}

export function zoneAbbreviation(iso: string, zone: string): string {
  try {
    const part = new Intl.DateTimeFormat("en-GB", { timeZone: zone, timeZoneName: "short" }).formatToParts(new Date(iso));
    return part.find((item) => item.type === "timeZoneName")?.value ?? format(zoned(iso, zone), "zzz");
  } catch {
    return format(zoned(iso, zone), "zzz");
  }
}

/** "15:00 IST" — the time in one zone, with its abbreviation. */
export function timeIn(iso: string, zone: string): string {
  return `${format(zoned(iso, zone), "HH:mm")} ${zoneAbbreviation(iso, zone)}`;
}

/** "15:00 IST · 10:30 CET" when the event zone differs from the display zone. */
export function bothZones(iso: string, eventZone: string): string {
  const display = displayZone();
  const own = timeIn(iso, eventZone);
  if (eventZone === display) return own;
  return `${timeIn(iso, display)} · ${own}`;
}

/** The calendar day an instant falls on, in a zone. */
export function dayKey(iso: string, zone: string): string {
  return format(zoned(iso, zone), "yyyy-MM-dd");
}

export function hourOf(iso: string, zone: string): number {
  return Number(format(zoned(iso, zone), "H"));
}

/** Monday-first week containing the given date, as day keys in the given zone. */
export function weekDays(anchor: Date, zone: string): string[] {
  const monday = startOfWeek(zoned(anchor.toISOString(), zone), { weekStartsOn: 1 });
  return Array.from({ length: 7 }, (_, offset) =>
    format(addDays(monday, offset), "yyyy-MM-dd"),
  );
}

/** A query window with a day of slack either side for events crossing midnight. */
export function windowFor(days: string[], zone: string): { start: string; end: string } {
  const first = TZDate.tz(zone, new Date(`${days[0]}T00:00:00`).getTime());
  const last = TZDate.tz(zone, new Date(`${days[days.length - 1]}T00:00:00`).getTime());
  return {
    start: addDays(startOfDay(first), -1).toISOString(),
    end: addDays(endOfDay(last), 1).toISOString(),
  };
}
