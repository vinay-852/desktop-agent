// The entry point: routing is explained, correctable, and honest when nothing fits.
import { expect, test } from "@playwright/test";
import { route } from "../src/lib/routing";
import { signIn } from "./harness";

const CATALOGUE = {
  items: [
    { name: "chat", description: "General conversation." },
    { name: "calendar", description: "Events and scheduling." },
    { name: "task", description: "Tasks and reminders." },
    { name: "documents", description: "Answers from your files." },
    { name: "research", description: "Compares sources." },
    { name: "table", description: "Tables." },
    { name: "personal", description: "Preferences." },
  ],
};

test.describe("routing rules", () => {
  const items = CATALOGUE.items;

  test("a request about events and tasks goes to both", () => {
    const chosen = route("Sort out my week and move my calendar meeting", items);
    const names = chosen.map((item) => item.assistant.name);
    expect(names).toContain("calendar");
    expect(names).toContain("task");
  });

  test("each choice carries the phrase that triggered it", () => {
    const [first] = route("Move my calendar meeting", items);
    expect(first!.reason).toContain("calendar");
  });

  test("at most two assistants take a request", () => {
    const chosen = route("calendar task documents research table personal", items);
    expect(chosen.length).toBeLessThanOrEqual(2);
  });

  test("nothing specific falls back to general chat, and says so", () => {
    const [only] = route("hello there", items);
    expect(only!.assistant.name).toBe("chat");
    expect(only!.reason).toContain("nothing specific matched");
  });
});

async function openEntry(page: import("@playwright/test").Page, extra: Record<string, unknown> = {}) {
  await signIn(page);
  await page.route("**/api/v1/assistants", (r) => r.fulfill({ status: 200, json: CATALOGUE }));
  for (const [pattern, body] of Object.entries(extra)) {
    await page.route(`**${pattern}`, (r) => r.fulfill({ status: 200, json: body }));
  }
  await page.getByRole("button", { name: "Assistants", exact: true }).click();
}

test("a request shows which assistants took it and why", async ({ page }) => {
  await openEntry(page, {
    "/api/v1/assistants/calendar/messages": {
      reply: "I moved the meeting.",
      conversation_id: "c1",
      model: "gpt-4o-mini",
      usage: { tokens_in: 300, tokens_out: 88, cost_usd: 0.004 },
    },
  });
  await page.getByLabel("Ask anything").fill("Move my calendar meeting to Thursday");
  await page.locator(".ask-row").getByRole("button", { name: "Send" }).click();

  await expect(page.getByText("Sent to 1 assistant")).toBeVisible();
  await expect(page.locator(".routing-card")).toContainText("calendar");
  await expect(page.locator(".routing-card")).toContainText("mentions events or scheduling");
  await expect(page.getByText("I moved the meeting.")).toBeVisible();
  await expect(page.getByText(/tokens/)).toBeVisible();
});

test("a wrong choice can be corrected", async ({ page }) => {
  await openEntry(page, {
    "/api/v1/assistants/calendar/messages": {
      reply: "ok", conversation_id: null, model: "m", usage: { tokens_in: 1, tokens_out: 1, cost_usd: 0 },
    },
  });
  await page.getByLabel("Ask anything").fill("Move my calendar meeting");
  await page.locator(".ask-row").getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".routing-card")).toBeVisible();

  await page.getByRole("button", { name: "Send to a different assistant" }).click();
  await expect(page.locator(".routing-card")).toHaveCount(0);
});

test("a request nothing can handle says so with two ways forward", async ({ page }) => {
  await openEntry(page);
  await page.route("**/api/v1/assistants/chat/messages", (r) =>
    r.fulfill({ status: 500, json: { error: { code: "no_tool", message: "no tool for that" } } }),
  );
  await page.getByLabel("Ask anything").fill("book me a taxi");
  await page.locator(".ask-row").getByRole("button", { name: "Send" }).click();

  await expect(page.getByText("No assistant fits this request")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create an assistant" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a tool" })).toBeVisible();
});

test("each assistant shows its description and an on/off switch", async ({ page }) => {
  await openEntry(page);
  const rows = page.locator(".assistant-row");
  await expect(rows).toHaveCount(7);
  const calendar = rows.filter({ hasText: "calendar" });
  await expect(calendar).toContainText("Events and scheduling");
  const toggle = page.getByRole("switch", { name: "calendar enabled" });
  await expect(toggle).toBeChecked();
  await toggle.click();
  await expect(toggle).not.toBeChecked();
});
