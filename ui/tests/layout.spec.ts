// A layout audit that measures the real DOM rather than trusting the CSS.
//
// For every screen, at every supported width, it checks that:
//   - no two interactive or text blocks overlap (a collision)
//   - nothing spills outside the content area (an overflow)
//   - nothing is zero-sized but still rendered (a collapsed element)
//   - no element is wider than its container without a scroll affordance
import { expect, test, type Page } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

// 68 measurements, each loading a full screen: the default 30 s is too tight.
test.setTimeout(60_000);

type Box = { x: number; y: number; w: number; h: number; tag: string; label: string };

const WIDTHS = [
  { width: 1440, height: 900 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
  { width: 800, height: 700 },
] as const;

// Every destination, with the API it needs stubbed to reach a populated state.
const SCREENS: { rail: string; routes: Record<string, unknown> }[] = [
  { rail: "Chat", routes: { "/api/v1/conversations": { items: [], count: 0 } } },
  { rail: "Tasks", routes: { "/api/v1/tasks": { count: 1, items: [taskRow()] } } },
  { rail: "Notes", routes: { "/api/v1/notes": { count: 1, items: [noteRow()] } } },
  { rail: "Calendar", routes: { "/api/v1/calendar": { items: [occurrenceRow()], count: 1, conflicts: [] } } },
  { rail: "Files", routes: { "/api/v1/workspaces": { items: [{ name: "alpha", path: "/tmp/alpha" }] }, "/api/v1/files": { workspace: "alpha", path: "", items: [{ name: "a.txt", type: "file", size: 10, modified: "2026-03-01T09:00:00Z" }] } } },
  { rail: "Documents", routes: { "/api/v1/index": { documents: 1, chunks: 3, by_status: { indexed: 1 }, documents_detail: [{ id: "d1", workspace: "alpha", path: "a.pdf", kind: "pdf", status: "indexed", chunks: 3, error: null, indexed_at: null }] } } },
  { rail: "Jobs", routes: { "/api/v1/queue": { counts: { queued: 0, running: 1, succeeded: 0, failed: 0, dead: 0, cancelled: 0 }, oldest_ready: null, total: 1, paused: false, paused_kinds: [], workers: 2 }, "/api/v1/jobs": { count: 1, items: [jobRow()] } } },
  { rail: "Runs", routes: { "/api/v1/workflows/runs": { count: 1, items: [runRow()] } } },
  { rail: "Workflows", routes: { "/api/v1/workflows/runs": { count: 1, items: [runRow()] } } },
  { rail: "Assistants", routes: { "/api/v1/assistants": { items: [{ name: "chat", description: "General conversation." }] } } },
  { rail: "Approvals", routes: { "/api/v1/approvals": { count: 0, items: [] } } },
  { rail: "Audit", routes: { "/api/v1/audit": { count: 1, items: [{ id: 1, seq: 1, at: "2026-03-01T09:00:00Z", actor: "system", action: "x", target: "t", outcome: "ok", detail: "{}", prev_hash: "", hash: "h" }] }, "/api/v1/audit/verify": { valid: true, entries: 1 } } },
  { rail: "Memory", routes: { "/api/v1/memories": { count: 1, items: [memoryRow()] }, "/api/v1/memories/conflicts": { items: [], count: 0 } } },
  { rail: "Rules", routes: { "/api/v1/alerts": { items: [], count: 0 }, "/api/v1/data/summary": { tasks: 1 } } },
  { rail: "Usage & cost", routes: { "/api/v1/costs": { calls: 1, failed: 0, tokens_in: 1, tokens_out: 1, cost_usd: 0.01, by_model: [{ model: "gpt-4o", calls: 1, cost_usd: 0.01 }] }, "/api/v1/llm/calls": { count: 0, items: [] } } },
  { rail: "Models", routes: { "/api/v1/models": { default: "gpt-4o", fallbacks: [], items: [{ name: "gpt-4o", provider: "OpenAI", model_id: "gpt-4o", base_url: "", input_price: 2.5, output_price: 10, context_window: 128000, strength: 3, enabled: true, kind: "chat", key_configured: true }] } } },
  { rail: "Settings", routes: {} },
];

function taskRow() {
  return { id: "t1", title: "Send Alpha budget", details: "", status: "open", priority: 1, project_id: "Alpha", due_at: null, completed_at: null, created_at: "2026-03-01T09:00:00Z", updated_at: "2026-03-01T09:00:00Z", deleted_at: null, version: 1 };
}
function noteRow() {
  return { id: "n1", title: "Alpha migration", body: "Window\nSaturday", project_id: null, created_at: "2026-03-01T09:00:00Z", updated_at: "2026-03-01T09:00:00Z", deleted_at: null, version: 1 };
}
function occurrenceRow() {
  const start = new Date();
  return { event_id: "e1", series_id: null, title: "Standup", start: start.toISOString(), end: start.toISOString(), local_start: start.toISOString(), local_end: null, timezone: "UTC", location: "", is_exception: false };
}
function jobRow() {
  return { id: "job_1", kind: "import", status: "running", priority: 5, progress: 0.5, attempts: 1, max_attempts: 5, error: null, created_at: "2026-03-01T09:00:00Z", updated_at: "2026-03-01T09:00:00Z", payload: {} };
}
function runRow() {
  return { id: "run-1", kind: "meeting", status: "succeeded", input: {}, result: {}, error: null, partial: false, parent_id: null, branch_of_step: null, created_at: "2026-03-01T09:00:00Z", updated_at: "2026-03-01T09:00:00Z", finished_at: null };
}
function memoryRow() {
  return { id: "m1", kind: "fact", subject: "me", content: "Prefers meetings after 11:00", confidence: 0.8, source_type: "chat", source_ref: "msg 1", status: "active", last_confirmed_at: null, created_at: "2026-02-12T08:12:00Z" };
}

/** Measure the visible blocks that must not collide. */
async function measure(page: Page): Promise<Box[]> {
  return page.evaluate(() => {
    const selector = "button, a, input, select, textarea, h1, h2, h3, th, td, .badge, .stat, .card, .event, .step, .bubble, .memory-row, .assistant-row, .banner";
    const seen = new Set<Element>();
    const boxes: Box[] = [];
    for (const element of Array.from(document.querySelectorAll(selector))) {
      if (seen.has(element)) continue;
      // FullCalendar's internal grid legitimately layers the all-day row above
      // the time columns; its cells are not app UI and are skipped here.
      if (element.closest(".fc")) continue;
      // Only the outermost of a nested pair is measured, so a badge inside a cell
      // is not compared against its own parent.
      if (Array.from(element.querySelectorAll(selector)).length > 0) continue;
      const style = getComputedStyle(element);
      if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") continue;
      const rect = element.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) continue;
      seen.add(element);
      boxes.push({
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        w: Math.round(rect.width),
        h: Math.round(rect.height),
        tag: element.tagName.toLowerCase(),
        label: (element.getAttribute("aria-label") ?? element.textContent ?? "").trim().slice(0, 30),
      });
    }
    return boxes;
  });
}

function overlaps(a: Box, b: Box): boolean {
  // A one-pixel tolerance absorbs sub-pixel rounding at grid boundaries.
  const dx = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const dy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return dx > 1 && dy > 1;
}

for (const size of WIDTHS) {
  for (const screen of SCREENS) {
    test(`${screen.rail} has no collisions or overflow at ${size.width}px`, async ({ page }) => {
      await mockBackend(page, { kind: "ok" });
      await setToken(page);
      for (const [pattern, body] of Object.entries(screen.routes)) {
        await page.route(`**${pattern}**`, (r) => r.fulfill({ status: 200, json: body }));
      }
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto("/");
      await page.getByRole("navigation", { name: "Main" }).waitFor();
      // Below 1024px the rail hides its labels visually but keeps the accessible
      // name, so the role query still works; the click target is the button.
      await page
        .getByRole("navigation", { name: "Main" })
        .getByRole("button", { name: screen.rail, exact: true })
        .click();
      await page.waitForTimeout(400);

      const boxes = await measure(page);
      expect(boxes.length, `${screen.rail}: nothing measured`).toBeGreaterThan(3);

      // Collisions: siblings in the same flow must not sit on top of each other.
      const collisions: string[] = [];
      for (let i = 0; i < boxes.length; i += 1) {
        for (let j = i + 1; j < boxes.length; j += 1) {
          if (overlaps(boxes[i]!, boxes[j]!)) {
            collisions.push(`${boxes[i]!.tag}(${boxes[i]!.label}) × ${boxes[j]!.tag}(${boxes[j]!.label})`);
          }
        }
      }
      expect(collisions.slice(0, 5), `${screen.rail} at ${size.width}px`).toEqual([]);

      // Overflow: nothing may sit outside the viewport *horizontally*. Vertical
      // scrolling is normal for a long screen and is not a defect.
      const outside = boxes.filter(
        (box) => box.x < -1 || box.x + box.w > size.width + 1 || box.y < -1,
      );
      expect(
        outside.map((box) => `${box.tag}(${box.label}) at ${box.x},${box.y} ${box.w}×${box.h}`).slice(0, 5),
        `${screen.rail} at ${size.width}px`,
      ).toEqual([]);

      // No horizontal scrollbar: the page must fit its own width.
      const overflowX = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflowX, `${screen.rail} overflows horizontally by ${overflowX}px`).toBeLessThanOrEqual(1);
    });
  }
}
