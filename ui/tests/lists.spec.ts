// The six read states, exercised one by one. The distinction that matters most
// is empty vs no-search-results: the difference is whether a filter is active,
// not whether the list happens to be empty.
import { expect, test } from "@playwright/test";
import { note, openNotes, openTasks, route, signIn, task } from "./harness";

test("ready: rows render with the real columns", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [task()], count: 1 } });
  await openTasks(page);
  await expect(page.getByText("Send Alpha budget to Rohan")).toBeVisible();
  await expect(page.getByText("Today")).toBeVisible();
  await expect(page.getByText("High")).toBeVisible();
});

test("empty: no rows and no filter gives the empty state, not no-results", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", { kind: "json", body: { items: [], count: 0 } });
  await openTasks(page);
  await expect(page.getByText("No tasks yet")).toBeVisible();
  await expect(page.getByRole("button", { name: "New task" }).first()).toBeVisible();
  await expect(page.getByText(/No matches for/)).toHaveCount(0);
});

test("noResults: an empty filtered list says so and offers to clear", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/notes", { kind: "json", body: { items: [], count: 0 } });
  await page.route("**/api/v1/search*", (r) =>
    r.fulfill({ status: 200, json: { items: [], count: 0 } }),
  );
  await openNotes(page);
  await page.getByLabel("Search notes").fill("cutover");
  await expect(page.getByText(/No matches for/)).toBeVisible();
  await expect(page.getByText("No notes yet")).toHaveCount(0);
});

test("error: the backend's message is shown with a retry", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/tasks", {
    kind: "json",
    status: 500,
    body: { error: { code: "internal_error", message: "database is locked" } },
  });
  await openTasks(page);
  await expect(page.getByText("Could not load tasks")).toBeVisible();
  await expect(page.getByText(/database is locked/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("offline: cached rows stay visible behind the banner", async ({ page }) => {
  await signIn(page);
  let calls = 0;
  await page.route("**/api/v1/tasks*", async (r) => {
    calls += 1;
    if (calls === 1) return r.fulfill({ status: 200, json: { items: [task()], count: 1 } });
    return r.abort("connectionrefused");
  });
  await openTasks(page);
  await expect(page.getByText("Send Alpha budget to Rohan")).toBeVisible();

  // Changing the view refetches. The backend is now down, so the banner appears
  // while the last good rows stay on screen.
  await page.getByRole("button", { name: "Done" }).click();

  await expect(page.getByText("Backend not reachable.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry now" })).toBeVisible();
});

test("loading: a skeleton is shown before data arrives", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/tasks*", async (r) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    return r.fulfill({ status: 200, json: { items: [], count: 0 } });
  });
  await openTasks(page);
  await expect(page.getByRole("status", { name: "Loading" })).toBeVisible();
});
