// Runs and memory: a failure stays local to its step, a comparison names what
// changed, and every remembered fact can say why it is known.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";


// Playwright matches the MOST RECENTLY registered route, so specific paths must
// come after the broader ones or they are shadowed. This helper registers the
// broad handler first and each specific one afterwards.
async function mockRoutes(
  page: import("@playwright/test").Page,
  broad: [string, unknown],
  specific: Record<string, unknown>,
) {
  await page.route(`**${broad[0]}`, (r) => r.fulfill({ status: 200, json: broad[1] }));
  for (const [pattern, body] of Object.entries(specific)) {
    await page.route(`**${pattern}`, (r) => r.fulfill({ status: 200, json: body }));
  }
}

const RUNS = {
  items: [
    { id: "run-812", kind: "meeting", status: "failed", input: {}, result: null, error: "time-out", partial: true, parent_id: null, branch_of_step: null, created_at: "2026-03-03T21:14:00Z", updated_at: "2026-03-03T21:14:00Z", finished_at: null },
    { id: "run-811", kind: "presentation", status: "succeeded", input: {}, result: {}, error: null, partial: false, parent_id: null, branch_of_step: null, created_at: "2026-03-03T20:00:00Z", updated_at: "2026-03-03T20:00:00Z", finished_at: "2026-03-03T20:01:00Z" },
  ],
  count: 2,
};

const DETAIL = {
  run: RUNS.items[0],
  steps: [
    { id: 1, run_id: "run-812", seq: 1, node: "Read transcript", state: "{}", status: "ok", error: null, created_at: "2026-03-03T21:14:00Z" },
    { id: 2, run_id: "run-812", seq: 2, node: "Find decisions", state: "{}", status: "ok", error: null, created_at: "2026-03-03T21:14:00Z" },
    { id: 3, run_id: "run-812", seq: 3, node: "Find actions", state: "{}", status: "error", error: "time-out after 30 s", created_at: "2026-03-03T21:14:00Z" },
    { id: 4, run_id: "run-812", seq: 4, node: "Find trends", state: "{}", status: "ok", error: null, created_at: "2026-03-03T21:14:00Z" },
  ],
};

async function openRuns(page: import("@playwright/test").Page, extra: Record<string, unknown> = {}) {
  await signIn(page);
  await page.route("**/api/v1/workflows/runs?**", (r) => r.fulfill({ status: 200, json: RUNS }));
  await page.route("**/api/v1/workflows/runs", (r) => r.fulfill({ status: 200, json: RUNS }));
  // Specific routes last, so they win over the detail handler below.
  await page.route("**/api/v1/workflows/runs/run-812", (r) => r.fulfill({ status: 200, json: DETAIL }));
  for (const [pattern, body] of Object.entries(extra)) {
    await page.route(`**${pattern}`, (r) => r.fulfill({ status: 200, json: body }));
  }
  await page.getByRole("button", { name: "Runs", exact: true }).click();
}

test("a partly failed run says so in words", async ({ page }) => {
  await openRuns(page);
  await expect(page.getByText("Partly failed").first()).toBeVisible();
});

test("a failed step does not hide the steps that worked", async ({ page }) => {
  await openRuns(page);
  await page.getByRole("button", { name: "run-812" }).click();
  await expect(page.locator(".step")).toHaveCount(4);
  await expect(page.locator(".step-error")).toContainText("Find actions");
  await expect(page.locator(".step-error")).toContainText("time-out after 30 s");
  // The three that worked are still listed.
  await expect(page.getByText("Read transcript")).toBeVisible();
  await expect(page.getByText("Find trends")).toBeVisible();
});

test("resume, replay and branch are offered on a failed run", async ({ page }) => {
  await openRuns(page);
  await page.getByRole("button", { name: "run-812" }).click();
  for (const name of ["Resume from here", "Replay run", "Branch with changes"]) {
    await expect(page.getByRole("button", { name })).toBeVisible();
  }
});

test("resume posts to the run's resume endpoint", async ({ page }) => {
  await openRuns(page);
  const calls: string[] = [];
  await page.route("**/api/v1/workflows/runs/run-812/resume", (r) => {
    calls.push(r.request().method());
    return r.fulfill({ status: 202, json: {} });
  });
  await page.getByRole("button", { name: "run-812" }).click();
  await page.getByRole("button", { name: "Resume from here" }).click();
  await expect.poll(() => calls.length).toBe(1);
  expect(calls[0]).toBe("POST");
});

test("a comparison lists the keys that differ", async ({ page }) => {
  await openRuns(page, {
    "/api/v1/workflows/runs/run-812/compare*": {
      left: { id: "run-812", status: "failed", result: { summary: "unknown owner" }, partial: true },
      right: { id: "run-815", status: "succeeded", result: { summary: "Rohan" }, partial: false },
      differing_keys: ["summary"],
    },
  });
  await page.getByRole("button", { name: "run-812" }).click();
  await page.getByLabel("Compare with another run").fill("run-815");
  await expect(page.getByText(/1 differing key/)).toBeVisible();
  await expect(page.getByText("Changed")).toBeVisible();
});

const MEMORIES = {
  count: 2,
  items: [
    { id: "mem_1", kind: "fact", subject: "me", content: "Prefers meetings after 11:00", confidence: 0.8, source_type: "chat", source_ref: "message 42", status: "active", last_confirmed_at: null, created_at: "2026-02-12T08:12:00Z" },
    { id: "mem_2", kind: "fact", subject: "me", content: "Uses detailed summaries", confidence: 0.6, source_type: "chat", source_ref: "message 77", status: "active", last_confirmed_at: null, created_at: "2026-02-20T10:00:00Z" },
  ],
};

const EXPLAIN = {
  memory: MEMORIES.items[0],
  provenance: {
    source_type: "chat", source_ref: "message 42", confidence: 0.8,
    created_at: "2026-02-12T08:12:00Z", last_confirmed_at: null,
    history: [{ version: 1, kind: "created", at: "2026-02-12T08:12:00Z", actor: "assistant" }],
  },
  conflicts: [],
};

async function openMemory(page: import("@playwright/test").Page, extra: Record<string, unknown> = {}) {
  await signIn(page);
  // Broad first, specific after: a later route wins in Playwright.
  await page.route("**/api/v1/memories?**", (r) => r.fulfill({ status: 200, json: MEMORIES }));
  await page.route("**/api/v1/memories", (r) => r.fulfill({ status: 200, json: MEMORIES }));
  await page.route("**/api/v1/memories/conflicts*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  for (const [pattern, body] of Object.entries(extra)) {
    await page.route(`**${pattern}`, (r) => r.fulfill({ status: 200, json: body }));
  }
  await page.getByRole("button", { name: "Memory", exact: true }).click();
}

test("every fact shows where it came from", async ({ page }) => {
  await openMemory(page);
  await expect(page.getByText("Prefers meetings after 11:00")).toBeVisible();
  await expect(page.getByText(/chat · learned/).first()).toBeVisible();
});

test("why does Lumi know this shows the source and the history", async ({ page }) => {
  await openMemory(page, { "/api/v1/memories/mem_1/explain": EXPLAIN });
  await page.getByRole("button", { name: "Why?" }).first().click();
  const panel = page.getByRole("complementary", { name: "Why does Lumi know this?" });
  await expect(panel).toContainText("Source: chat · message 42");
  await expect(panel).toContainText("confidence 0.80");
  await expect(panel).toContainText("v1 created");
});

test("a conflicting fact is marked as needing a choice", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/memories**", (r) => r.fulfill({ status: 200, json: MEMORIES }));
  await page.route("**/api/v1/memories/conflicts*", (r) =>
    r.fulfill({ status: 200, json: { items: [{ id: 3, memory_a: "mem_1", memory_b: "mem_2", status: "open" }], count: 1 } }),
  );
  await page.getByRole("button", { name: "Memory", exact: true }).click();

  await expect(page.getByText("needs your choice").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Keep A" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Keep B" })).toBeVisible();
});

test("deleting a fact is available and says it stops being used", async ({ page }) => {
  await openMemory(page, { "/api/v1/memories/mem_1/explain": EXPLAIN });
  await page.getByRole("button", { name: "Why?" }).first().click();
  await expect(page.getByText(/Deleting it also stops it being used/)).toBeVisible();
});
