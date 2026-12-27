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
  await expect(page.getByText(/Good (morning|afternoon|evening)/)).toBeVisible();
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

test("calendar has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  const start = new Date();
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7) + 2);
  start.setHours(15, 0, 0, 0);
  await page.route("**/api/v1/calendar*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [
          {
            event_id: "evt_1", series_id: "ser_1", title: "Hello Foods weekly",
            start: start.toISOString(), end: new Date(start.getTime() + 3_600_000).toISOString(),
            local_start: start.toISOString(), local_end: null, timezone: "Europe/Zurich",
            location: "", is_exception: false,
          },
        ],
        count: 1,
        conflicts: [],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Calendar", exact: true }).click();
  await expect(page.locator(".fc-chip").first()).toBeVisible();
  await scan(page, "calendar");
});

test("files has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/workspaces*", (r) =>
    r.fulfill({ status: 200, json: { items: [{ name: "alpha", path: "/home/me/Work/Alpha" }] } }),
  );
  await page.route("**/api/v1/files*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        workspace: "alpha",
        path: "",
        items: [
          { name: "Reports", type: "dir", size: 4096, modified: "2026-03-01T09:10:00Z" },
          { name: "Risks.md", type: "file", size: 6144, modified: "2026-03-01T09:00:00Z" },
        ],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Files", exact: true }).click();
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();
  await expect(page.getByText("Risks.md")).toBeVisible();
  await scan(page, "files");
});

test("chat has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await scan(page, "chat");
});

test("jobs has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/queue*", (r) =>
    r.fulfill({ status: 200, json: { counts: { queued: 0, running: 1, succeeded: 2, failed: 0, dead: 0, cancelled: 0 }, oldest_ready: null, total: 3, paused: false, paused_kinds: [], workers: 2 } }),
  );
  await page.route("**/api/v1/jobs**", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [
          {
            id: "job_1", kind: "import.documents", status: "running", priority: 5, progress: 0.5,
            attempts: 1, max_attempts: 5, error: null, created_at: "2026-03-01T09:00:00Z",
            updated_at: "2026-03-01T09:00:00Z", payload: {},
          },
        ],
        count: 1,
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Jobs", exact: true }).click();
  await expect(page.locator("tbody .badge")).toBeVisible();
  await scan(page, "jobs");
});

test("uploads has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await scan(page, "uploads");
});

test("knowledge has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/index*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        documents: 1, chunks: 12, by_status: { indexed: 1 },
        documents_detail: [
          { id: "d1", workspace: "alpha", path: "Reports/budget.xlsx", kind: "xlsx", status: "indexed", chunks: 12, error: null, indexed_at: "2026-03-01T09:00:00Z" },
        ],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("rowheader", { name: "Reports/budget.xlsx" })).toBeVisible();
  await scan(page, "knowledge-index");
});

test("contradictions have no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/index*", (r) =>
    r.fulfill({ status: 200, json: { documents: 0, chunks: 0, by_status: {}, documents_detail: [] } }),
  );
  await page.route("**/api/v1/contradictions*", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [
          { id: 7, question: "Alpha total budget", document_a: "budget.xlsx", chunk_a: 4, document_b: "plan.docx", chunk_b: 11, explanation: "The approved budget is $1.4M.", status: "open", created_at: "2026-03-03T09:00:00Z" },
        ],
        count: 1,
      },
    }),
  );
  await page.route("**/api/v1/eval/runs*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await page.getByRole("radio", { name: "Contradictions & quality" }).click();
  await expect(page.locator(".source-card").first()).toBeVisible();
  await scan(page, "knowledge-contradictions");
});

test("approval dialog has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/approvals", (r) =>
    r.fulfill({
      status: 200,
      json: {
        count: 1,
        items: [
          {
            id: "apr_1", assistant: "Calendar assistant", action: "send 3 invites",
            args: { to: "Rohan" }, reason: "R3 · needs approval", status: "pending",
            conversation_id: null, result: null, created_at: new Date().toISOString(), decided_at: null,
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Approvals", exact: true }).click();
  await page.getByRole("button", { name: "Review" }).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await scan(page, "approval-dialog");
});

test("privacy has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/alerts*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.route("**/api/v1/data/summary*", (r) => r.fulfill({ status: 200, json: { tasks: 143 } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Rules", exact: true }).click();
  await expect(page.getByText("Erase my data")).toBeVisible();
  await scan(page, "privacy");
});

test("the workflow canvas has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/workflows/definitions", (r) =>
    r.fulfill({ status: 200, json: { items: [], count: 0 } }),
  );
  await page.route("**/api/v1/workflows/runs?**", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Workflows", exact: true }).click();
  await expect(page.locator(".step-buttons button").first()).toBeVisible();
  await scan(page, "workflows");
});

test("the entry point has no violations", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/assistants", (r) =>
    r.fulfill({ status: 200, json: { items: [{ name: "chat", description: "General conversation." }] } }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Assistants", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Assistants" })).toBeVisible();
  await scan(page, "entry-point");
});

test("a 2 px focus ring is present and never removed", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();

  // Focus a known control rather than relying on tab order, which depends on
  // whatever rendered first.
  await page.getByRole("button", { name: "Chat", exact: true }).focus();
  await page.keyboard.press("Tab");

  const outline = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return null;
    const style = getComputedStyle(el);
    return { width: style.outlineWidth, style: style.outlineStyle, tag: el.tagName };
  });
  expect(outline).not.toBeNull();
  expect(outline!.width).toBe("2px");
  expect(outline!.style).not.toBe("none");
});
