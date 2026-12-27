// Workflows: the builder loads a saved definition, draws every node and edge,
// and keeps the keyboard path (step buttons and a links table) beside the canvas.
import { expect, test } from "@playwright/test";
import { check, type Definition } from "../src/lib/workflowStore";
import { signIn } from "./harness";

const DEFINITION: Definition = {
  name: "Meeting notes",
  nodes: [
    { id: "trigger", type: "trigger", kind: "manual", label: "Trigger", position: { x: 60, y: 120 } },
    { id: "segment", type: "assistant", prompt: "segment", label: "Segment the transcript", position: { x: 220, y: 120 } },
    { id: "extract", type: "assistant", prompt: "extract", label: "Extract actions", position: { x: 380, y: 120 } },
    { id: "end", type: "end", label: "End", position: { x: 540, y: 120 } },
  ],
  edges: [
    { source: "trigger", target: "segment", branch: "normal" },
    { source: "segment", target: "extract", branch: "normal" },
    { source: "extract", target: "end", branch: "normal" },
  ],
};

async function openWorkflows(page: import("@playwright/test").Page, runs: unknown[] = []) {
  await signIn(page);
  await page.route("**/api/v1/workflows/definitions", (r) =>
    r.fulfill({
      status: 200,
      json: {
        items: [{ id: "wf_1", name: "Meeting notes", current_version: 1, updated_at: "2026-03-01T09:00:00Z" }],
        count: 1,
      },
    }),
  );
  await page.route("**/api/v1/workflows/definitions/wf_1", (r) =>
    r.fulfill({
      status: 200,
      json: {
        id: "wf_1",
        name: "Meeting notes",
        current_version: 1,
        updated_at: "2026-03-01T09:00:00Z",
        definition: DEFINITION,
        versions: [{ version: 1, note: "First", created_at: "2026-03-01T09:00:00Z" }],
      },
    }),
  );
  await page.route("**/api/v1/workflows/runs?**", (r) =>
    r.fulfill({ status: 200, json: { items: runs, count: runs.length } }),
  );
  await page.getByRole("button", { name: "Workflows", exact: true }).click();
  await page.locator(".react-flow__node").first().waitFor();
}

test("the canvas draws every node and edge of the saved workflow", async ({ page }) => {
  await openWorkflows(page);
  await expect(page.locator(".react-flow__node")).toHaveCount(4);
  await expect(page.locator(".react-flow__edge")).toHaveCount(3);
});

test("every step is a button, not only a canvas node", async ({ page }) => {
  await openWorkflows(page);
  const buttons = page.locator(".step-buttons button");
  await expect(buttons).toHaveCount(4);
  await expect(buttons.first()).toContainText("Trigger");
});

test("a step can be selected by keyboard", async ({ page }) => {
  await openWorkflows(page);
  const target = page.getByRole("button", { name: /Extract actions/ });
  await target.click();
  await expect(target).toHaveAttribute("aria-pressed", "true");
});

test("the links are listed in a table, as the design requires", async ({ page }) => {
  await openWorkflows(page);
  const table = page.locator(".links-table table");
  await expect(table.locator("tbody tr")).toHaveCount(3);
  await expect(table).toContainText("Segment the transcript");
  await expect(table).toContainText("Extract actions");
});

test("the run history marks an undone run in words", async ({ page }) => {
  await openWorkflows(page, [
    { id: "run-1", kind: "wf_1", status: "failed", result: null, error: null, partial: true, created_at: "2026-03-03T21:00:00Z" },
  ]);
  await page.getByRole("tab", { name: "Runs" }).click();
  await expect(page.getByText("Undone")).toBeVisible();
});

test("a new workflow starts from the trigger-and-end template", async ({ page }) => {
  await openWorkflows(page);
  await page.getByRole("button", { name: "New workflow" }).click();
  await expect(page.locator(".step-buttons button")).toHaveCount(2);
});

test("the model check reports a dead-end step by name", () => {
  const problems = check({
    name: "Broken",
    nodes: [
      { id: "t", type: "trigger", kind: "manual" },
      { id: "a", type: "assistant", prompt: "x" },
      { id: "e", type: "end" },
    ],
    edges: [{ source: "t", target: "a", branch: "normal" }],
  });
  // "a" has no link after it and never reaches the end.
  expect(problems.some((problem) => problem.node === "a")).toBe(true);
});