// Every button must do something.
//
// Two bugs reached the user in the same shape: "New task" and "Save changes"
// rendered and did nothing, because the read path was built and the write path
// was not. This audit clicks every button on every screen and fails when a click
// produces no observable effect at all — no request, no DOM change, no dialog.
import { expect, test, type Page } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

test.setTimeout(90_000);

const SCREENS = [
  { rail: "Chat", routes: {} },
  { rail: "Tasks", routes: { "/api/v1/tasks": { count: 0, items: [] } } },
  { rail: "Notes", routes: { "/api/v1/notes": { count: 0, items: [] } } },
  { rail: "Calendar", routes: { "/api/v1/calendar": { items: [], count: 0, conflicts: [] } } },
  { rail: "Files", routes: { "/api/v1/workspaces": { items: [{ name: "w", path: "/tmp" }] }, "/api/v1/files": { workspace: "w", path: "", items: [] } } },
  { rail: "Documents", routes: { "/api/v1/index": { documents: 0, chunks: 0, by_status: {}, documents_detail: [] }, "/api/v1/contradictions": { items: [], count: 0 }, "/api/v1/eval/runs": { items: [], count: 0 } } },
  { rail: "Jobs", routes: { "/api/v1/queue": { counts: { queued: 0, running: 0, succeeded: 0, failed: 0, dead: 0, cancelled: 0 }, oldest_ready: null, total: 0, paused: false, paused_kinds: [], workers: 1 }, "/api/v1/jobs": { count: 0, items: [] } } },
  { rail: "Runs", routes: { "/api/v1/workflows/runs": { count: 0, items: [] } } },
  { rail: "Workflows", routes: { "/api/v1/workflows/definitions": { items: [], count: 0 }, "/api/v1/workflows/runs": { count: 0, items: [] } } },
  { rail: "Assistants", routes: { "/api/v1/assistants": { items: [{ name: "chat", description: "d" }] } } },
  { rail: "Approvals", routes: { "/api/v1/approvals": { count: 0, items: [] } } },
  { rail: "Audit", routes: { "/api/v1/audit": { count: 0, items: [] }, "/api/v1/audit/verify": { valid: true, entries: 0 } } },
  { rail: "Memory", routes: { "/api/v1/memories": { count: 0, items: [] }, "/api/v1/memories/conflicts": { items: [], count: 0 } } },
  { rail: "Rules", routes: { "/api/v1/alerts": { items: [], count: 0 }, "/api/v1/data/summary": {} } },
  { rail: "Usage & cost", routes: { "/api/v1/costs": { calls: 0, failed: 0, tokens_in: 0, tokens_out: 0, cost_usd: 0, by_model: [] }, "/api/v1/llm/calls": { count: 0, items: [] } } },
  { rail: "Models", routes: { "/api/v1/models": { default: null, fallbacks: [], items: [] } } },
  { rail: "Settings", routes: {} },
];

/** A fingerprint of the page: a click that changes nothing is inert. */
async function fingerprint(page: Page): Promise<string> {
  return page.evaluate(() => {
    const dialogs = document.querySelectorAll('[role="dialog"],[role="alertdialog"]').length;
    const alerts = document.querySelectorAll('[role="alert"]').length;
    const text = document.body.innerText;
    // A cheap whole-page hash: a banner above the content changes the head of the
    // text, which a tail slice would miss.
    let hash = 0;
    for (let index = 0; index < text.length; index += 1) {
      hash = (hash * 31 + text.charCodeAt(index)) | 0;
    }
    // State that a click can change without changing any text: which control is
    // pressed, focused, or expanded. Without this, "New chat" on an empty list and
    // an already-active filter both look inert.
    const pressed = Array.from(document.querySelectorAll('[aria-pressed="true"],[aria-selected="true"],[aria-expanded="true"],[aria-checked="true"]'))
      .map((el) => el.getAttribute("aria-label") ?? el.textContent?.trim().slice(0, 12))
      .join(",");
    const focused = document.activeElement?.getAttribute("aria-label") ?? document.activeElement?.tagName ?? "";
    const checked = Array.from(document.querySelectorAll<HTMLInputElement>('input[type="checkbox"]'))
      .map((el) => String(el.checked))
      .join(",");
    const counts = document.querySelectorAll(".event,.tool-card,.assistant-row,.step,.memory-row,.note-item,.chat-item").length;
    return `${dialogs}|${alerts}|${hash}|${pressed}|${focused}|${counts}|${checked}`;
  });
}

for (const screen of SCREENS) {
  test(`${screen.rail}: every button has an effect`, async ({ page }) => {
    await mockBackend(page, { kind: "ok" });
    await setToken(page);
    for (const [pattern, body] of Object.entries(screen.routes)) {
      await page.route(`**${pattern}**`, (r) => r.fulfill({ status: 200, json: body }));
    }

    const requests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/api/")) requests.push(request.url());
    });

    await page.goto("/");
    await page.getByRole("navigation", { name: "Main" }).waitFor();
    await page.getByRole("button", { name: screen.rail, exact: true }).click();
    await page.waitForTimeout(300);

    const content = page.locator("main.content");
    const interactive = content
      .getByRole("button")
      .or(content.getByRole("tab"))
      .or(content.getByRole("switch"))
      .or(content.getByRole("radio"))
      .or(content.getByRole("link"));
    const count = await interactive.count();
    expect(count, `${screen.rail}: no interactive controls found`).toBeGreaterThan(0);

    // Buttons whose effect is a notice that replaces itself on the next click are
    // checked explicitly rather than by fingerprint.
    const EXPLICIT: Record<string, string> = {
      "Add folder": "Folders are configured by your backend",
    };
    // Buttons that move the canvas selection rather than changing page text.
    const SELECTS_NODE = /needs|problem|link after|reach|End step|trigger|variable|loop/;

    const inert: string[] = [];

    for (let index = 0; index < count; index += 1) {
      const button = interactive.nth(index);
      if (!(await button.isVisible().catch(() => false))) continue;
      if (await button.isDisabled().catch(() => false)) continue;

      const label = (await button.textContent().catch(() => ""))?.trim().slice(0, 24) ?? "?";
      // Rail and navigation buttons are covered by the layout audit, not here.
      const before = await fingerprint(page);
      const requestsBefore = requests.length;
      const focusBefore = await page.evaluate(() => document.activeElement?.outerHTML.length ?? 0);

      await button.click({ timeout: 3000 }).catch(() => undefined);
      await page.waitForTimeout(250);

      const after = await fingerprint(page);
      const madeRequest = requests.length > requestsBefore;
      // A click that moves focus somewhere new has also done something.
      const focusMoved = (await page.evaluate(() => document.activeElement?.outerHTML.length ?? 0)) !== focusBefore;
      if (after === before && !madeRequest && !focusMoved) {
        if (SELECTS_NODE.test(label)) continue;
        const expected = EXPLICIT[label];
        if (expected) {
          const seen = await page.getByText(expected).count();
          if (seen > 0) continue;
        }
        inert.push(label || "(no label)");
        await page.keyboard.press("Escape").catch(() => undefined);
      }
    }

    expect([...new Set(inert)], `${screen.rail}: buttons with no effect`).toEqual([]);
  });
}
