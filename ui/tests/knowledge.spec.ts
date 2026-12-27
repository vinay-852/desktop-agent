// Knowledge: index state, a contradiction never auto-resolved, and citations that
// work from the keyboard as well as the pointer.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";

const STATUS = {
  documents: 3,
  chunks: 42,
  by_status: { indexed: 2, failed: 1 },
  documents_detail: [
    { id: "d1", workspace: "alpha", path: "Reports/budget.xlsx", kind: "xlsx", status: "indexed", chunks: 20, error: null, indexed_at: "2026-03-01T09:00:00Z" },
    { id: "d2", workspace: "alpha", path: "plan.docx", kind: "docx", status: "indexed", chunks: 20, error: null, indexed_at: "2026-03-01T09:00:00Z" },
    { id: "d3", workspace: "alpha", path: "old-scan.pdf", kind: "pdf", status: "failed", chunks: 2, error: "scanned image, no text", indexed_at: null },
  ],
};

async function openKnowledge(page: import("@playwright/test").Page, extra: Record<string, unknown> = {}) {
  await signIn(page);
  await page.route("**/api/v1/workspaces", (r) =>
    r.fulfill({ status: 200, json: { items: [{ name: "workspace", path: "/tmp/workspace" }] } }),
  );
  await page.route("**/api/v1/files?**", (r) =>
    r.fulfill({ status: 200, json: { items: [{ name: "Reports", type: "dir" }] } }),
  );
  await page.route("**/api/v1/index*", (r) => r.fulfill({ status: 200, json: STATUS }));
  await page.route("**/api/v1/contradictions*", (r) =>
    r.fulfill({ status: 200, json: { items: [], count: 0 } }),
  );
  await page.route("**/api/v1/eval/runs*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  for (const [pattern, body] of Object.entries(extra)) {
    await page.route(`**${pattern}`, (r) => r.fulfill({ status: 200, json: body }));
  }
  await page.getByRole("button", { name: "Documents", exact: true }).click();
}

test("the index shows counts and per-document status", async ({ page }) => {
  await openKnowledge(page);
  await expect(page.locator(".stat").nth(0)).toContainText("3");
  await expect(page.getByRole("rowheader", { name: "Reports/budget.xlsx" })).toBeVisible();
  await expect(page.getByText("Could not read (1)")).toBeVisible();
});

test("an unreadable document states its reason", async ({ page }) => {
  await openKnowledge(page);
  await page.getByText("Could not read (1)").click();
  await expect(page.getByText("scanned image, no text")).toBeVisible();
});

test("indexing reports the job and says nothing is indexed twice", async ({ page }) => {
  await openKnowledge(page, { "/api/v1/index/scan": { job_id: "job_9" } });
  // A workspace has to be picked before indexing can start.
  await page.locator(".multiselect-trigger").first().click();
  await page.locator(".multiselect-option").first().click();
  await page.getByRole("button", { name: "Add to index" }).click();
  await expect(page.getByText(/Indexing started \(job job_9\)/)).toBeVisible();
  await expect(page.getByText(/nothing is indexed twice/)).toBeVisible();
});

test("an empty index shows the empty state", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/index*", (r) =>
    r.fulfill({ status: 200, json: { documents: 0, chunks: 0, by_status: {}, documents_detail: [] } }),
  );
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  await expect(page.getByText("No folders indexed yet")).toBeVisible();
});

const CONTRADICTION = {
  items: [
    {
      id: 7,
      question: "Alpha total budget",
      document_a: "Alpha budget v3.xlsx",
      chunk_a: 4,
      document_b: "Alpha plan (draft).docx",
      chunk_b: 11,
      explanation: "The approved budget is $1.4M; the draft says $1.2M.",
      status: "open",
      created_at: "2026-03-03T09:00:00Z",
    },
  ],
  count: 1,
};

test("a contradiction shows both sources and never picks one", async ({ page }) => {
  await openKnowledge(page, { "/api/v1/contradictions": CONTRADICTION });
  await page.getByRole("radio", { name: "Contradictions & quality" }).click();

  await expect(page.locator(".source-card").nth(0)).toContainText("Alpha budget v3.xlsx");
  await expect(page.locator(".source-card").nth(1)).toContainText("Alpha plan (draft).docx");
  await expect(page.getByText(/does not pick one/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Dismiss" })).toBeVisible();
});

test("the source panes have a keyboard-resizable separator", async ({ page }) => {
  await openKnowledge(page, { "/api/v1/contradictions": CONTRADICTION });
  await page.getByRole("radio", { name: "Contradictions & quality" }).click();
  const handle = page.getByRole("separator", { name: "Resize the source panes" });
  await expect(handle).toBeVisible();
});

const ASK = {
  reply: "The budget is $1.4M [1].",
  found: true,
  sources: [
    { document: "Alpha budget v3.xlsx", path: "Reports/budget.xlsx", chunk: 4, excerpt: "approved budget is $1.4M", score: 0.91 },
  ],
  conflicts: [],
  usage: { model: "gpt-4o", tokens_in: 10, tokens_out: 5, cost_usd: 0.001 },
};

test("a citation opens on keyboard focus, not only on hover", async ({ page }) => {
  await openKnowledge(page, { "/api/v1/knowledge/ask": ASK });
  await page.getByRole("radio", { name: "Contradictions & quality" }).click();

  await page.getByLabel("Ask your documents").fill("What is the budget?");
  await page.locator(".ask").getByRole("button", { name: "Ask" }).click();

  await expect(page.getByText("$1.4M")).toBeVisible();
  const chip = page.getByRole("button", { name: /\[1\]/ });
  await chip.focus();
  await expect(page.getByRole("note")).toContainText("Alpha budget v3.xlsx");
  await expect(page.getByRole("note")).toContainText("approved budget is $1.4M");
});

test("the quality chart carries a text summary", async ({ page }) => {
  await openKnowledge(page, {
    "/api/v1/eval/runs": {
      items: [{ id: 5, ran_at: "2026-03-03T09:00:00Z", k: 6, questions: 24, recall: 0.79, mrr: 0.61, details: "[]" }],
      count: 1,
    },
  });
  await page.getByRole("radio", { name: "Contradictions & quality" }).click();
  // The summary appears twice on purpose: a visible caption and a visually
  // hidden copy for assistive technology.
  await expect(page.locator(".chart figcaption").getByText(/Recall 0.79 over 24 questions/)).toBeVisible();
});
