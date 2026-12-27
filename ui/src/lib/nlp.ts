// "When (type it in words)": parse a phrase, then show how it was understood
// before anything is saved. attachments/TRANSCRIPT.md "Event Editor · Repeats
// & Date Phrases".
//
// Recurrence words are mapped here because a date parser returns the first
// matching date, not a rule: "every wednesday 3pm" must become weekly + WE,
// not next Wednesday.

export type ParsedWhen = {
  start: Date;
  freq: "daily" | "weekly" | "monthly" | null;
  byweekday: string[] | null;
  hour: number;
  minute: number;
  echo: string;
};

const WEEKDAYS: Record<string, string> = {
  monday: "MO", tuesday: "TU", wednesday: "WE", thursday: "TH",
  friday: "FR", saturday: "SA", sunday: "SU",
  mon: "MO", tue: "TU", wed: "WE", thu: "TH", fri: "FR", sat: "SA", sun: "SU",
};

const DAY_INDEX: Record<string, number> = { MO: 1, TU: 2, WE: 3, TH: 4, FR: 5, SA: 6, SU: 0 };

export function parseWhen(phrase: string, now = new Date()): ParsedWhen | null {
  const text = phrase.trim().toLowerCase();
  if (!text) return null;

  // A bare number is not a time: "sometime soonish" must not parse.
  const timeMatch = text.match(/\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b/);
  let hour = 9;
  let minute = 0;
  if (timeMatch) {
    hour = Number(timeMatch[1] ?? timeMatch[4]);
    minute = Number(timeMatch[2] ?? timeMatch[5] ?? 0);
    const suffix = timeMatch[3];
    if (suffix === "pm" && hour < 12) hour += 12;
    if (suffix === "am" && hour === 12) hour = 0;
  }

  const weekdayToken = Object.keys(WEEKDAYS).find((name) => text.includes(name));
  const dateWord = /\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun|every|daily|weekly|monthly)\b/.test(text);
  if (!timeMatch && !dateWord) return null;
  const freq = /\bevery\s+day\b|\bdaily\b/.test(text)
    ? "daily"
    : /\bevery\s+(mon|tue|wed|thu|fri|sat|sun)/.test(text) || /\bweekly\b/.test(text)
      ? "weekly"
      : /\bmonthly\b|\bevery\s+month\b/.test(text)
        ? "monthly"
        : null;

  const start = new Date(now);
  start.setSeconds(0, 0);
  start.setHours(hour, minute, 0, 0);

  const byweekday = freq === "weekly" && weekdayToken ? [WEEKDAYS[weekdayToken]!] : null;

  if (byweekday) {
    const target = DAY_INDEX[byweekday[0]!]!;
    const delta = (target - start.getDay() + 7) % 7;
    start.setDate(start.getDate() + delta);
  } else if (/\btomorrow\b/.test(text)) {
    start.setDate(start.getDate() + 1);
  }

  const dayName = start.toLocaleDateString("en-GB", { weekday: "long" });
  const dateText = start.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const timeText = start.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const echo =
    freq === "weekly" && byweekday
      ? `every ${dayName} at ${timeText}, starting ${dateText}`
      : freq === "daily"
        ? `every day at ${timeText}, starting ${dateText}`
        : `${dateText} at ${timeText} (${zone})`;

  return { start, freq, byweekday, hour, minute, echo };
}
