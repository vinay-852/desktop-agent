// The accessibility gate. Every screen the user can reach is scanned, because
// the design document's checklist is pass/fail, not advisory.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

async function scan(page: import("@playwright/test").Page, label: string) {
  const results = await new AxeBuilder({ page }).withTags(WCAG).analyze();
  const summary = results.violations.map((v) => `${v.id} (${v.nodes.length})`).join(", ");
  expect(results.violations, `${label}: ${summary}`).toEqual([]);
}

test("connect screen has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await page.goto("/");
  await scan(page, "connect");
});

test("connect error states have no violations", async ({ page }) => {
  await mockBackend(page, { kind: "unauthorized" });
  await setToken(page);
  await page.goto("/");
  await expect(page.getByRole("alert")).toBeVisible();
  await scan(page, "connect-bad-token");
});

test("chat welcome has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await expect(page.getByText("Good evening, Meera")).toBeVisible();
  await scan(page, "chat-welcome");
});

test("settings has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await scan(page, "settings");
});

test("settings with a field error has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Max parallel background jobs").fill("abc");
  await scan(page, "settings-error");
});

test("dark theme has no violations", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("lumi.theme", "dark"));
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await scan(page, "chat-welcome-dark");
});

test("tasks list has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/tasks*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [
          {
            id: "tsk_1", title: "Send Alpha budget", details: "", status: "open", priority: 1,
            project_id: "Alpha", due_at: null, completed_at: null, created_at: "2026-03-01T09:00:00Z",
            updated_at: "2026-03-01T09:00:00Z", deleted_at: null, version: 1,
          },
        ],
        count: 1,
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  await expect(page.getByText("Send Alpha budget")).toBeVisible();
  await scan(page, "tasks");
});

test("tasks editor has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/tasks*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [
          {
            id: "tsk_1", title: "Send Alpha budget", details: "", status: "open", priority: 1,
            project_id: "Alpha", due_at: null, completed_at: null, created_at: "2026-03-01T09:00:00Z",
            updated_at: "2026-03-01T09:00:00Z", deleted_at: null, version: 1,
          },
        ],
        count: 1,
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  await page.getByRole("button", { name: "Send Alpha budget" }).click();
  await scan(page, "tasks-editor");
});

test("a 2 px focus ring is present and never removed", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.keyboard.press("Tab");
  const outline = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return null;
    const style = getComputedStyle(el);
    return { width: style.outlineWidth, style: style.outlineStyle };
  });
  expect(outline).not.toBeNull();
  expect(outline!.width).toBe("2px");
  expect(outline!.style).not.toBe("none");
});
