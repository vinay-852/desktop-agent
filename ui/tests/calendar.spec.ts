// Calendar: the zone on a chip, repeat markers, clashes, and the natural-language
// date phrase. The backend expands recurrence, so the client only renders.
import { expect, test } from "@playwright/test";
import { parseWhen } from "../src/lib/nlp";
import { signIn } from "./harness";

// Wednesday of the current Monday-first week, so the occurrence always falls
// inside the rendered window whatever day the suite runs on.
function occurrence(overrides: Partial<Record<string, unknown>> = {}) {
  const now = new Date();
  const monday = new Date(now);
  monday.setDate(now.getDate() - ((now.getDay() + 6) % 7));
  const start = new Date(monday);
  start.setDate(monday.getDate() + 2);
  start.setHours(15, 0, 0, 0);
  return {
    event_id: "evt_1",
    series_id: null,
    title: "Hello Foods weekly",
    start: start.toISOString(),
    end: new Date(start.getTime() + 3_600_000).toISOString(),
    local_start: start.toISOString(),
    local_end: null,
    timezone: "Europe/Zurich",
    location: "",
    is_exception: false,
    ...overrides,
  };
}

async function openCalendar(page: import("@playwright/test").Page, body: unknown) {
  await signIn(page);
  await page.route("**/api/v1/calendar*", (r) => r.fulfill({ status: 200, json: body }));
  await page.getByRole("button", { name: "Calendar", exact: true }).click();
}

test("an event chip shows its own zone beside the display zone", async ({ page }) => {
  await openCalendar(page, { items: [occurrence()], count: 1, conflicts: [] });
  const chip = page.locator(".fc-chip").first();
  await expect(chip.locator(".fc-chip-title")).toContainText("Hello Foods weekly");
  // Both zones: the display zone and the event's own.
  await expect(chip.locator(".fc-chip-zone")).toContainText("·");
  await expect(chip.locator(".fc-chip-zone")).toContainText("CET");
});

test("a repeating event is marked with a word, not only a symbol", async ({ page }) => {
  await openCalendar(page, { items: [occurrence({ series_id: "ser_1" })], count: 1, conflicts: [] });
  await expect(page.locator(".fc-chip").first()).toContainText("Repeats");
});

test("a clash is marked with an icon and a word", async ({ page }) => {
  const first = occurrence();
  const second = occurrence({ event_id: "evt_2", title: "Beacon review" });
  await openCalendar(page, {
    items: [first, second],
    count: 2,
    conflicts: [{ first: "evt_1", second: "evt_2", start: first.start, end: first.end }],
  });
  await expect(page.locator(".fc-chip-clash").first()).toContainText("Clash");
});

test("a moved occurrence says so", async ({ page }) => {
  await openCalendar(page, {
    items: [occurrence({ series_id: "ser_1", is_exception: true })],
    count: 1,
    conflicts: [],
  });
  await expect(page.locator(".fc-chip").first()).toContainText("Moved");
});

test("the empty week shows the empty state", async ({ page }) => {
  await openCalendar(page, { items: [], count: 0, conflicts: [] });
  await expect(page.locator(".fc")).toBeVisible();
  await expect(page.getByText("Nothing scheduled")).toBeVisible();
});

test("the view switches to month and keeps the events", async ({ page }) => {
  await openCalendar(page, { items: [occurrence()], count: 1, conflicts: [] });
  await page.getByRole("button", { name: "Month" }).click();
  await expect(page.locator(".fc-dayGridMonth-view")).toBeVisible();
  await expect(page.locator(".fc-chip-title").first()).toContainText("Hello Foods weekly");
});

// The date phrase parser is pure, so its boundaries are tested directly.
test.describe("date phrases", () => {
  const now = new Date("2026-03-02T10:00:00"); // a Monday

  test("a weekly phrase becomes a rule, not one date", () => {
    const parsed = parseWhen("every wednesday 3pm", now)!;
    expect(parsed.freq).toBe("weekly");
    expect(parsed.byweekday).toEqual(["WE"]);
    expect(parsed.hour).toBe(15);
    expect(parsed.echo).toContain("every Wednesday at 15:00");
  });

  test("a plain phrase is one event", () => {
    const parsed = parseWhen("tomorrow 9am", now)!;
    expect(parsed.freq).toBeNull();
    expect(parsed.hour).toBe(9);
  });

  test("pm is converted, and 12am is midnight", () => {
    expect(parseWhen("3pm", now)!.hour).toBe(15);
    expect(parseWhen("12am", now)!.hour).toBe(0);
    expect(parseWhen("12pm", now)!.hour).toBe(12);
  });

  test("daily is recognised", () => {
    expect(parseWhen("every day 8am", now)!.freq).toBe("daily");
  });

  test("an unreadable phrase returns null rather than a wrong date", () => {
    expect(parseWhen("sometime soonish", now)).toBeNull();
  });
});
