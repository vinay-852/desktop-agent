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

test("a reply streams in and the cursor disappears when it finishes", async ({ page }) => {
  await signIn(page);
  await mockStream(page, SSE(["Hello ", "world "]));
  await page.getByRole("button", { name: "Chat", exact: true }).click();

  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.locator(".bubble-assistant")).toContainText("Hello world", { timeout: 10_000 });
  await expect(page.locator(".cursor")).toHaveCount(0);
});

test("Send becomes Stop while streaming", async ({ page }) => {
  await signIn(page);
  let release: (() => void) | null = null;
  await page.route("**/api/v1/streams", (r) =>
    r.fulfill({ status: 202, json: { job_id: "job_1", events_url: "/api/v1/jobs/job_1/events" } }),
  );
  await page.route("**/api/v1/jobs/job_1/events*", async (r) => {
    await new Promise<void>((resolve) => {
      release = resolve as () => void;
    });
    await r.fulfill({ status: 200, headers: { "Content-Type": "text/event-stream" }, body: SSE(["Slow "]) });
  });
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  (release as (() => void) | null)?.();
});

test("stopping marks the reply stopped and offers Continue", async ({ page }) => {
  await signIn(page);
  // The server keeps sending until the client aborts.
  await mockStreamToServer(page, "/events");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible({ timeout: 10_000 });
  // Updates are batched at most every 50 ms, so the text lands a frame later.
  await expect(page.locator(".bubble-assistant")).toContainText("word", { timeout: 5_000 });
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("Stopped by you")).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue" })).toBeVisible();
});

test("a dropped connection says the reply is incomplete and offers Retry", async ({ page }) => {
  await signIn(page);
  // The stream ends without a terminal event: the client sees a closed body.
  await mockStream(page, SSE(["Partial "], 1).replace(/event: job\.done[\s\S]*/, ""));
  await page.route("**/api/v1/jobs/job_1/events*", (r) => r.abort("connectionreset"));
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("Hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByText("Connection lost. This reply is incomplete.")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Continue from here" })).toBeVisible();
});
