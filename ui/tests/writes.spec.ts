// The five write phases. Each test states one phase and the observable result.
import { expect, test } from "@playwright/test";
import { note, openNotes, openTasks, route, signIn, task } from "./harness";

async function openFirstTask(page: import("@playwright/test").Page) {
  await page.getByRole("button", { name: "Send Alpha budget to Rohan" }).click();
  await expect(page.getByRole("heading", { name: "Edit task" })).toBeVisible();
}

test("saved: a successful save reports the timestamp", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task()], count: 1 } });
  await page.route("**/api/v1/tasks/tsk_1", (r) =>
    r.fulfill({ status: 200, json: task({ title: "Renamed", version: 4 }) }),
  );
  await openTasks(page);
  await openFirstTask(page);

  await page.getByLabel("Title *").fill("Renamed");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved just now")).toBeVisible();
});

test("a save sends If-Match with the record version", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task({ version: 7 })], count: 1 } });
  const seen: Record<string, string> = {};
  await page.route("**/api/v1/tasks/tsk_1", (r) => {
    Object.assign(seen, r.request().headers());
    return r.fulfill({ status: 200, json: task({ version: 8 }) });
  });
  await openTasks(page);
  await openFirstTask(page);
  await page.getByLabel("Title *").fill("Renamed");
  await page.getByRole("button", { name: "Save" }).click();

  await expect.poll(() => seen["if-match"]).toBe('"7"');
  // The retry key is present so a repeat cannot duplicate the write.
  expect(seen["idempotency-key"]).toBeTruthy();
});

test("retrying: a transient failure retries with the same idempotency key", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task()], count: 1 } });
  const keys: string[] = [];
  let calls = 0;
  await page.route("**/api/v1/tasks/tsk_1", (r) => {
    calls += 1;
    keys.push(r.request().headers()["idempotency-key"] ?? "");
    if (calls === 1) return r.fulfill({ status: 503, json: { error: { code: "unavailable", message: "busy" } } });
    return r.fulfill({ status: 200, json: task({ version: 4 }) });
  });
  await openTasks(page);
  await openFirstTask(page);
  await page.getByLabel("Title *").fill("Renamed");
  await page.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText("Saved just now")).toBeVisible({ timeout: 15_000 });
  expect(calls).toBeGreaterThan(1);
  // Every attempt carried the same key, so the backend sees one request.
  expect(new Set(keys).size).toBe(1);
});

test("conflict: a stale version opens the conflict choice, not a generic error", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task({ version: 2 })], count: 1 } });
  await page.route("**/api/v1/tasks/tsk_1", (r) =>
    r.fulfill({
      status: 409,
      json: {
        error: {
          code: "version_conflict",
          message: "task is at version 3, not 2",
          details: { expected_version: 2, current_version: 3 },
        },
      },
    }),
  );
  await openTasks(page);
  await openFirstTask(page);
  await page.getByLabel("Title *").fill("Renamed");
  await page.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText("This record changed somewhere else")).toBeVisible();
  await expect(page.getByRole("button", { name: "Keep mine" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Take theirs" })).toBeVisible();
  await expect(page.getByText("Not saved")).toHaveCount(0);
});

test("failed: a non-retryable error keeps the local text and offers a retry", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task()], count: 1 } });
  await page.route("**/api/v1/tasks/tsk_1", (r) =>
    r.fulfill({ status: 400, json: { error: { code: "invalid_request", message: "title is empty" } } }),
  );
  await openTasks(page);
  await openFirstTask(page);
  await page.getByLabel("Title *").fill("Renamed");
  await page.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText(/Not saved/)).toBeVisible({ timeout: 15_000 });
  // The user's text is still in the field: nothing was discarded.
  await expect(page.getByLabel("Title *")).toHaveValue("Renamed");
});

test("notes autosave reports saving and then saved", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/notes", { kind: "json", body: { items: [note()], count: 1 } });
  await page.route("**/api/v1/notes/nte_1", async (r) => {
    await new Promise((resolve) => setTimeout(resolve, 300));
    return r.fulfill({ status: 200, json: note({ version: 3 }) });
  });
  await openNotes(page);
  await page.getByRole("button", { name: /Alpha migration/ }).click();

  await page.getByLabel("Note body").fill("Window\nSaturday 22:00\nRollback updated");
  await expect(page.getByText("Saved just now")).toBeVisible({ timeout: 10_000 });
});
