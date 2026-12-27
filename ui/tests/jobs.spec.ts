// Jobs and uploads: the run vocabulary, retries, and resumable transfers.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";

function job(overrides: Record<string, unknown> = {}) {
  return {
    id: "job_1",
    kind: "import.documents",
    status: "running",
    priority: 5,
    progress: 0.62,
    attempts: 1,
    max_attempts: 5,
    error: null,
    created_at: "2026-03-01T09:00:00Z",
    updated_at: "2026-03-01T09:00:00Z",
    payload: {},
    ...overrides,
  };
}

const QUEUE = { counts: { queued: 2, running: 1, succeeded: 3, failed: 1, dead: 0, cancelled: 0 }, oldest_ready: null, total: 7, paused: false, paused_kinds: [], workers: 2 };

async function openJobs(page: import("@playwright/test").Page, jobs: unknown[], queue = QUEUE) {
  await signIn(page);
  await page.route("**/api/v1/queue*", (r) => r.fulfill({ status: 200, json: queue }));
  await page.route("**/api/v1/jobs**", (r) => r.fulfill({ status: 200, json: { items: jobs, count: jobs.length } }));
  await page.getByRole("button", { name: "Jobs", exact: true }).click();
}

test("the queue shows running, waiting, failed and finished counts", async ({ page }) => {
  await openJobs(page, [job()]);
  const stats = page.locator(".stat");
  await expect(stats.nth(0)).toContainText("Running");
  await expect(stats.nth(0)).toContainText("1");
  await expect(stats.nth(2)).toContainText("Failed");
});

test("a running job shows progress, its status and a cancel action", async ({ page }) => {
  await openJobs(page, [job()]);
  await expect(page.getByRole("progressbar", { name: "job_1 progress" })).toBeVisible();
  await expect(page.locator("tbody .badge")).toContainText("Running");
  await expect(page.getByRole("button", { name: "Cancel" })).toBeVisible();
});

test("a failed job offers a retry and states how many tries it had", async ({ page }) => {
  await openJobs(page, [job({ status: "failed", attempts: 3, error: "timed out" })]);
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(page.getByText("3 of 5")).toBeVisible();
  await expect(page.getByText("timed out")).toBeVisible();
});

test("retry posts to the job's retry endpoint", async ({ page }) => {
  await openJobs(page, [job({ status: "failed" })]);
  const calls: string[] = [];
  await page.route("**/api/v1/jobs/job_1/retry", (r) => {
    calls.push(r.request().method());
    return r.fulfill({ status: 200, json: {} });
  });
  await page.getByRole("button", { name: "Retry" }).click();
  await expect.poll(() => calls.length).toBe(1);
  expect(calls[0]).toBe("POST");
});

test("the queue can be paused and the button flips", async ({ page }) => {
  await signIn(page);
  // One handler answers both the poll and the pause, so there is no race between
  // a 2 s refetch and a route registered later. The state flips after the POST.
  let paused = false;
  // Registered last so it wins for /queue/pause; the broader handler below only
  // answers the poll.
  await page.route("**/api/v1/queue**", (r) =>
    r.fulfill({ status: 200, json: { ...QUEUE, paused } }),
  );
  await page.route("**/api/v1/queue/pause", (r) => {
    paused = true;
    return r.fulfill({ status: 200, json: {} });
  });
  await page.route("**/api/v1/jobs**", (r) =>
    r.fulfill({ status: 200, json: { items: [job()], count: 1 } }),
  );
  await page.getByRole("button", { name: "Jobs", exact: true }).click();

  await page.getByRole("button", { name: "Pause new jobs" }).click();
  await expect(page.getByRole("button", { name: "Resume new jobs" })).toBeVisible({ timeout: 10_000 });
});

test("an empty queue says so", async ({ page }) => {
  await openJobs(page, []);
  await expect(page.getByText("Nothing in the queue")).toBeVisible();
});

test("an unsafe file is refused with a reason and never uploaded", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Jobs", exact: true }).click();
  const uploads: string[] = [];
  await page.route("**/api/v1/uploads*", (r) => {
    uploads.push(r.request().url());
    return r.fulfill({ status: 201, json: { id: "up_1" } });
  });

  await page.locator('input[type="file"]').setInputFiles({
    name: "setup.exe",
    mimeType: "application/octet-stream",
    buffer: Buffer.from("MZ"),
  });

  await expect(page.getByText("not a document type")).toBeVisible();
  expect(uploads).toHaveLength(0);
});

test("an allowed file uploads and reaches done", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Jobs", exact: true }).click();
  await page.route("**/api/v1/uploads", (r) =>
    r.fulfill({ status: 201, json: { id: "up_1", workspace: "workspace", path: "notes.pdf", size: 4, received: 0, status: "open" } }),
  );
  await page.route("**/api/v1/uploads/up_1?*", (r) =>
    r.fulfill({ status: 200, json: { id: "up_1", received: 4 } }),
  );
  await page.route("**/api/v1/uploads/up_1/complete", (r) =>
    r.fulfill({ status: 200, json: { id: "up_1", status: "complete" } }),
  );

  await page.locator('input[type="file"]').setInputFiles({
    name: "notes.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("data"),
  });

  await expect(page.getByText("done", { exact: false })).toBeVisible({ timeout: 10_000 });
});
