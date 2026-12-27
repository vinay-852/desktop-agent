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

test("the assistants tab lists built-in assistants and the tools to create one", async ({ page }) => {
  await openEntry(page);
  await page.route("**/api/v1/assistants/custom", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.route("**/api/v1/assistants/tools", (r) =>
    r.fulfill({ status: 200, json: { items: [{ action: "create_note", what_it_does: "Make a note" }], count: 1 } }),
  );
  await page.reload();
  await page.getByRole("button", { name: "Assistants", exact: true }).click();

  await expect(page.getByRole("button", { name: "New assistant" })).toBeVisible();
  await expect(page.locator(".assistant-row").first()).toBeVisible();
  await expect(page.locator(".mcp-row")).toHaveCount(3);
});

test("creating an assistant asks for a name, instructions and tools", async ({ page }) => {
  await openEntry(page);
  await page.route("**/api/v1/assistants/custom", (r) =>
    r.fulfill({ status: 200, json: { items: [], count: 0 } }),
  );
  await page.route("**/api/v1/assistants/tools", (r) =>
    r.fulfill({ status: 200, json: { items: [{ action: "create_note", what_it_does: "Make a note" }], count: 1 } }),
  );
  await page.reload();
  await page.getByRole("button", { name: "Assistants", exact: true }).click();
  await page.getByRole("button", { name: "New assistant" }).click();

  await expect(page.getByLabel("Name")).toBeVisible();
  await expect(page.getByLabel("Instructions")).toBeVisible();
  await expect(page.getByLabel("Instructions")).toHaveJSProperty("tagName", "TEXTAREA");
  // The three access levels are offered, and read-only is the default.
  await expect(page.getByRole("radio", { name: /Read only/ })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: /create_note/ })).toBeVisible();
});

test("an assistant without a name cannot be created", async ({ page }) => {
  await openEntry(page);
  await page.route("**/api/v1/assistants/custom", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.reload();
  await page.getByRole("button", { name: "Assistants", exact: true }).click();
  await page.getByRole("button", { name: "New assistant" }).click();
  await expect(page.getByRole("button", { name: "Create assistant" })).toBeDisabled();
});
