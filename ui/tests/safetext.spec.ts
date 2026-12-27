// Model output is untrusted. These are the guarantees that make it safe.
import { expect, test } from "@playwright/test";
import { isSafeHref } from "../src/components/SafeMarkdown";
import { money } from "../src/screens/Cost";

test.describe("link policy", () => {
  test("http, https, mailto and in-app links are allowed", () => {
    for (const href of ["https://example.com", "http://example.com", "mailto:a@b.c", "/notes", "#top"]) {
      expect(isSafeHref(href), href).toBe(true);
    }
  });

  test("javascript and data schemes are refused", () => {
    for (const href of ["javascript:alert(1)", "data:text/html,<script>", "vbscript:x", "file:///etc/passwd"]) {
      expect(isSafeHref(href), href).toBe(false);
    }
  });

  test("an empty href is refused", () => {
    expect(isSafeHref(undefined)).toBe(false);
  });
});

test.describe("cost formatting", () => {
  test("a fraction of a cent keeps its precision", () => {
    expect(money(0.004)).toBe("$0.004");
    expect(money(0.021)).toBe("$0.021");
  });

  test("a whole-dollar amount does not gain noise", () => {
    expect(money(19.6)).toBe("$19.60");
  });
});

// End-to-end: hostile model output goes through the real renderer.
test("markdown renders formatting, and hostile content cannot execute", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("lumi.token", "t"));
  await page.route("**/api/v1/health", (r) =>
    r.fulfill({ status: 200, json: { status: "ok", app_version: "0", api_version: "v1" } }),
  );
  await page.route("**/api/v1/streams", (r) =>
    r.fulfill({ status: 202, json: { job_id: "job_1", events_url: "/sse-fixture/done" } }),
  );

  // A reply that looks harmless and carries an image with an event handler, a
  // script tag, and a javascript: link. Built with JSON.stringify so the SSE
  // frame is exactly what the server would send.
  const hostile = [
    "**Bold** and `code`",
    "",
    '<img src=x onerror="window.__pwned=1">',
    "",
    "<script>window.__pwned=1</script>",
    "",
    "[click](javascript:alert(1))",
    "",
    "[ok](https://example.com)",
    "",
  ].join("\n");
  const frame = `id: 1\nevent: chunk\ndata: ${JSON.stringify({ index: 0, text: hostile })}\n\n`;
  const done = 'event: job.done\ndata: {"status":"done"}\n\n';

  await page.route("**/sse-fixture/done*", (r) =>
    r.fulfill({
      status: 200,
      headers: { "Content-Type": "text/event-stream" },
      body: frame + done,
    }),
  );

  await page.goto("/");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("hi");
  await page.getByRole("button", { name: "Send" }).click();

  const bubble = page.locator(".bubble-assistant");
  await expect(bubble.locator("strong")).toHaveText("Bold", { timeout: 10_000 });
  await expect(bubble.locator("code").first()).toHaveText("code");

  // Nothing executed.
  expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBeUndefined();
  // No image element survived sanitising.
  await expect(bubble.locator("img")).toHaveCount(0);
  // The javascript: link is a blocked chip, not an anchor.
  await expect(bubble.locator("a[href^='javascript']")).toHaveCount(0);
  await expect(bubble.locator(".link-blocked")).toContainText("click");
  // A safe link stays a link.
  await expect(bubble.locator("a[href='https://example.com']")).toHaveCount(1);
});
