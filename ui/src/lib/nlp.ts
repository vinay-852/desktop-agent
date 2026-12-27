// "When (type it in words)": parse a phrase, then show how it was understood
// before anything is saved. attachments/TRANSCRIPT.md "Event Editor · Repeats
// & Date Phrases".
//
// Two libraries do the work. chrono-node turns words into a date and time;
// rrule turns "every wednesday" into a repeat rule. Neither does both: a date
// parser returns the first matching date, so "every wednesday 3pm" would silently
// become one Wednesday without the rule.
import * as chrono from "chrono-node";
import * as rruleModule from "rrule";

// rrule ships CommonJS plus an ES build. Vite picks the ES build and exposes named
// exports; Node (which runs the tests) loads CommonJS and exposes them under
// `default`. Reading either keeps one import working in both.
const RRule: typeof rruleModule.RRule =
  rruleModule.RRule ?? (rruleModule as unknown as { default: typeof rruleModule }).default.RRule;

export type ParsedWhen = {
  start: Date;
  freq: "daily" | "weekly" | "monthly" | null;
  interval: number;
  byweekday: string[] | null;
  hour: number;
  minute: number;
  echo: string;
};

const CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"] as const;
const NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const FREQ: Record<number, ParsedWhen["freq"]> = {
  [RRule.DAILY]: "daily",
  [RRule.WEEKLY]: "weekly",
  [RRule.MONTHLY]: "monthly",
};

const REPEAT_WORDS = /\b(every|each|daily|weekly|monthly|weekdays?)\b/i;

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

function describe(freq: NonNullable<ParsedWhen["freq"]>, interval: number, days: string[] | null): string {
  if (freq === "weekly" && days && days.length > 0) {
    const names = days.map((code) => NAMES[CODES.indexOf(code as (typeof CODES)[number])]);
    return interval === 1 ? `every ${names.join(" and ")}` : `every ${interval} weeks on ${names.join(" and ")}`;
  }
  const unit = { daily: "day", weekly: "week", monthly: "month" }[freq];
  return interval === 1 ? `every ${unit}` : `every ${interval} ${unit}s`;
}

export function parseWhen(phrase: string, now = new Date()): ParsedWhen | null {
  const text = phrase.trim();
  if (!text) return null;

  // forwardDate keeps "3pm" and "wednesday" in the future, which is what someone
  // scheduling an event means.
  const found = chrono.parse(text, now, { forwardDate: true });
  const hit = found[0];
  if (!hit) return null;

  const start = hit.start.date();
  const hasTime = hit.start.isCertain("hour");

  let freq: ParsedWhen["freq"] = null;
  let interval = 1;
  let byweekday: string[] | null = null;

  if (REPEAT_WORDS.test(text)) {
    // Hand rrule only the words that describe the repeat. The clock time is
    // removed, but the weekday stays: "every wednesday", not just "every".
    const withoutTime = text
      .replace(/\b(at\s+)?\d{1,2}(:\d{2})?\s*(am|pm)\b|\b(at\s+)?\d{1,2}:\d{2}\b/gi, " ")
      .replace(/\s+/g, " ")
      .trim();
    const attempts = [withoutTime];
    for (const attempt of attempts) {
      if (!attempt) continue;
      try {
        const options = RRule.parseText(attempt.toLowerCase());
        const mapped = options && options.freq !== undefined ? FREQ[options.freq] : null;
        if (mapped) {
          freq = mapped;
          interval = options?.interval ?? 1;
          const days = options?.byweekday;
          if (Array.isArray(days) && days.length > 0) {
            byweekday = days.map((day) =>
              typeof day === "string"
                ? day
                : typeof day === "number"
                  ? CODES[day]!
                  : CODES[day.weekday]!,
            );
          }
          break;
        }
      } catch {
        // Not a rule rrule understands; try the next form.
      }
    }
  }

  // A repeat on named days starts on one of them, not on the day the phrase
  // happened to resolve to.
  const hour = hasTime ? start.getHours() : 9;
  const minute = hasTime ? start.getMinutes() : 0;
  if (!hasTime) start.setHours(hour, minute, 0, 0);

  const clock = `${pad(hour)}:${pad(minute)}`;
  const echo = freq
    ? `${describe(freq, interval, byweekday)} at ${clock}`
    : `${start.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })} at ${clock}`;

  return { start, freq, interval, byweekday, hour, minute, echo };
}
