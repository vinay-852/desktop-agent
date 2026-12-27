// Workflows and monitoring: the canvas is not the only way to read the graph, and
// a forecast is a range with a likelihood rather than a single number.
import { expect, test } from "@playwright/test";
import { graphFor, layout, validate } from "../src/lib/graphs";
import { forecast, withinBudget } from "../src/screens/Monitoring";
import { signIn } from "./harness";

test.describe("graph model", () => {
  test("the meeting graph has the parallel branches the backend runs", () => {
    const graph = graphFor("meeting")!;
    expect(graph.nodes.map((n) => n.id)).toContain("extract_actions");
    expect(graph.nodes.map((n) => n.id)).toContain("extract_decisions");
    const fromSegment = graph.edges.filter((e) => e.from === "segment").map((e) => e.to);
    expect(fromSegment).toEqual(["extract_actions", "extract_decisions"]);
  });

  test("a healthy graph reports no problems", () => {
    for (const kind of ["meeting", "presentation", "email"]) {
      expect(validate(graphFor(kind)!), kind).toEqual([]);
    }
  });

  test("a step with nothing after it is reported by name", () => {
    const graph = {
      kind: "x",
      title: "x",
      nodes: [
        { id: "a", label: "Start", kind: "trigger" as const },
        { id: "b", label: "Loop", kind: "loop" as const },
        { id: "end", label: "End", kind: "end" as const },
      ],
      edges: [{ from: "a", to: "end", kind: "normal" as const }],
    };
    const issues = validate(graph);
    expect(issues).toHaveLength(1);
    expect(issues[0]!.message).toContain("Loop has no step after it");
  });

  test("layout puts a later step further right", () => {
    const positions = layout(graphFor("email")!);
    expect(positions.get("gather")!.x).toBeLessThan(positions.get("draft")!.x);
  });
});

test.describe("forecast", () => {
  test("a partial month projects forward", () => {
    const model = forecast(20, 10, 30);
    expect(model.perDay).toBeCloseTo(2);
    expect(model.projected).toBeCloseTo(60);
  });

  test("the range is wider with less data", () => {
    const few = forecast(10, 3, 30);
    const many = forecast(10, 20, 30);
    expect(few.high - few.low).toBeGreaterThan(many.high - many.low);
  });

  test("a budget above the whole range is safe in every outcome", () => {
    expect(withinBudget(1000, 40, 60)).toBe(10);
  });

  test("a budget below the range is safe in none", () => {
    expect(withinBudget(10, 40, 60)).toBe(0);
  });

  test("a budget inside the range is answered as a count of ten", () => {
    const safe = withinBudget(50, 40, 60);
    expect(safe).toBe(5);
    expect(safe).toBeGreaterThan(0);
    expect(safe).toBeLessThan(10);
  });
});

async function openWorkflows(page: import("@playwright/test").Page, runs: unknown[] = []) {
  await signIn(page);
  await page.route("**/api/v1/workflows/runs?**", (r) =>
    r.fulfill({ status: 200, json: { items: runs, count: runs.length } }),
  );
  await page.getByRole("button", { name: "Workflows", exact: true }).click();
}

test("every step is a button, not only a canvas node", async ({ page }) => {
  await openWorkflows(page);
  const buttons = page.locator(".step-buttons button");
  await expect(buttons).toHaveCount(6);
  await expect(buttons.first()).toContainText("Trigger");
});

test("a step can be selected by keyboard", async ({ page }) => {
  await openWorkflows(page);
  const target = page.getByRole("button", { name: /Extract actions/ });
  await target.focus();
  await page.keyboard.press("Enter");
  await expect(target).toHaveAttribute("aria-pressed", "true");
});

test("the links are listed in a table, as the design requires", async ({ page }) => {
  await openWorkflows(page);
  const table = page.locator(".links-table table");
  await expect(table.locator("tbody tr")).toHaveCount(6);
  await expect(table).toContainText("Segment the transcript");
  await expect(table).toContainText("Create tasks");
});

test("the run history marks an undone run in words", async ({ page }) => {
  await openWorkflows(page, [
    { id: "run-1", kind: "meeting", status: "failed", input: {}, result: null, error: null, partial: true, parent_id: null, branch_of_step: null, created_at: "2026-03-03T21:00:00Z", updated_at: "2026-03-03T21:00:00Z", finished_at: null },
  ]);
  await expect(page.getByText("Undone")).toBeVisible();
});

test("switching workflow changes the steps", async ({ page }) => {
  await openWorkflows(page);
  await page.getByLabel("Workflow").selectOption("email");
  await expect(page.locator(".step-buttons button")).toHaveCount(3);
});
