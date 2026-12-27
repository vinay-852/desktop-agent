// The streaming client and the four stream states.
import { expect, test } from "@playwright/test";
import { parseFrames } from "../src/lib/stream";
import { signIn } from "./harness";

test.describe("frame parsing", () => {
  test("a frame becomes an event with its id and name", () => {
    const { events, rest } = parseFrames('id: 7\nevent: chunk\ndata: {"index":0,"text":"Hi "}\n\n');
    expect(rest).toBe("");
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({ id: "7", event: "chunk", data: { index: 0, text: "Hi " } });
  });

  test("a partial frame is kept, not parsed", () => {
    const { events, rest } = parseFrames('id: 1\nevent: chunk\ndata: {"text":"Hi');
    expect(events).toHaveLength(0);
    expect(rest).toContain("Hi");
  });

  test("several frames in one chunk all parse", () => {
    const { events } = parseFrames("id: 1\nevent: a\ndata: {}\n\nid: 2\nevent: b\ndata: {}\n\n");
    expect(events.map((e) => e.event)).toEqual(["a", "b"]);
  });

  test("a malformed frame is skipped without losing the others", () => {
    const { events } = parseFrames("event: bad\ndata: {oops\n\nevent: good\ndata: {}\n\n");
    expect(events.map((e) => e.event)).toEqual(["good"]);
  });
});

const SSE = (chunks: string[], id = 1) =>
  chunks.map((text, index) => `id: ${id + index}\nevent: chunk\ndata: ${JSON.stringify({ index, text })}\n\n`).join("") +
  `event: job.done\ndata: ${JSON.stringify({ status: "done" })}\n\n`;

// A stream that never terminates on its own, so the streaming state can be
// observed and stopped. Frames are flushed, then the body stays open.
async function mockSlowStream(page: import("@playwright/test").Page, frames: string[]) {
  await page.route("**/api/v1/streams", (r) =>
    r.fulfill({ status: 202, json: { job_id: "job_1", events_url: "/api/v1/jobs/job_1/events" } }),
  );
  await page.route("**/api/v1/jobs/job_1/events*", async (r) => {
    await r.fulfill({
      status: 200,
      headers: { "Content-Type": "text/event-stream" },
      body: frames.join(""),
    });
  });
}

// A real SSE server, started by the test run. Playwright's route fulfilment
// always ends a body, so the streaming states need a real socket to observe.
const SSE_BASE = "/sse-fixture";

async function mockStreamToServer(page: import("@playwright/test").Page, path: string) {
  await page.route("**/api/v1/streams", (r) =>
    r.fulfill({
      status: 202,
      json: { job_id: "job_1", events_url: `${SSE_BASE}${path}` },
    }),
  );
}

async function mockStream(page: import("@playwright/test").Page, body: string, opts: { dropAfter?: number } = {}) {
  await page.route("**/api/v1/streams", (r) =>
    r.fulfill({ status: 202, json: { job_id: "job_1", events_url: "/api/v1/jobs/job_1/events" } }),
  );
  await page.route("**/api/v1/jobs/job_1/events*", async (r) => {
    if (opts.dropAfter !== undefined) {
      const cut = body.slice(0, opts.dropAfter);
      await r.fulfill({
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
        body: cut,
      });
      return;
    }
    await r.fulfill({ status: 200, headers: { "Content-Type": "text/event-stream" }, body });
  });
}

async function mockReply(page: import("@playwright/test").Page, reply: string, opts: { delay?: number; fail?: boolean } = {}) {
  await page.route("**/api/v1/assistants/chat/messages", async (r) => {
    if (opts.fail) return r.fulfill({ status: 500, json: { error: { code: "llm_error", message: "boom" } } });
    if (opts.delay) await new Promise<void>((resolve) => setTimeout(resolve, opts.delay));
    return r.fulfill({
      status: 200,
      json: { reply, model: "m", tools_used: [], usage: { tokens_in: 1, tokens_out: 1, cost_usd: 0 } },
    });
  });
  await page.route("**/api/v1/models", (r) => r.fulfill({ status: 200, json: { items: [], default: null } }));
  await page.route("**/api/v1/conversations", (r) => r.fulfill({ status: 200, json: { items: [] } }));
}

test("a reply streams in and the cursor disappears when it finishes", async ({ page }) => {
  await signIn(page);
  await mockReply(page, "Hello world from the assistant");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.locator(".bubble-assistant")).toContainText("Hello world from the assistant", { timeout: 10_000 });
  await expect(page.locator(".cursor")).toHaveCount(0);
});

test("Send becomes Stop while the reply is coming in", async ({ page }) => {
  await signIn(page);
  await mockReply(page, "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen", { delay: 500 });
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
});

test("stopping keeps the partial reply and offers Continue", async ({ page }) => {
  await signIn(page);
  // Enough words that the reveal loop stays in the streaming state for a while,
  // so the test can stop it mid-reply.
  const long = Array.from({ length: 120 }, (_, i) => "word" + i).join(" ");
  await mockReply(page, long, { delay: 200 });
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible({ timeout: 10_000 });
  await expect(page.locator(".bubble-assistant")).toContainText("word3", { timeout: 5_000 });
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("Stopped by you")).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue" })).toBeVisible();
  // Continue reveals the rest of the already-fetched reply.
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.locator(".bubble-assistant")).toContainText("word119", { timeout: 10_000 });
});

test("a failed reply says it did not finish and offers Retry", async ({ page }) => {
  await signIn(page);
  await mockReply(page, "never", { fail: true });
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByText("boom")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});
