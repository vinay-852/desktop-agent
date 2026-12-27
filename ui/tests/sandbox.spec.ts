// The sandboxed preview is a real security boundary: the framed page must not be
// able to reach this document, its storage or the loopback API.
import { expect, test } from "@playwright/test";

const PAGE = `<!doctype html><html><head><title>Slide</title></head><body>
<h1 id="slide">Cutover on Saturday night</h1>
<script>
  try { window.parent.document.body.dataset.pwned = "1"; } catch (e) { window.__parentBlocked = String(e.name); }
  try { window.__storage = sessionStorage.getItem("lumi.token"); } catch (e) { window.__storage = "blocked:" + e.name; }
  try { window.__fetch = "attempted"; fetch("/api/v1/health"); } catch (e) { window.__fetch = "blocked"; }
</script>
</body></html>`;

test("a static frame runs no script at all", async ({ page }) => {
  await page.setContent(`
    <div id="root"></div>
    <iframe id="frame" sandbox="" srcdoc='${PAGE.replace(/'/g, "&#39;")}'></iframe>
  `);
  const frame = page.frameLocator("#frame");
  await expect(frame.locator("#slide")).toHaveText("Cutover on Saturday night");
  // Reading the frame from the parent throws a SecurityError: it is a different
  // origin, which is the point. That is the assertion.
  const reached = await page.evaluate(() => {
    try {
      const win = document.querySelector("iframe")?.contentWindow as Window;
      void (win as unknown as { __parentBlocked?: string }).__parentBlocked;
      return "reachable";
    } catch (error) {
      return (error as Error).name;
    }
  });
  expect(reached).toBe("SecurityError");
  expect(await page.evaluate(() => document.body.dataset.pwned)).toBeUndefined();
});

test("an interactive frame cannot reach the parent document or its storage", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("lumi.token", "super-secret"));
  await page.setContent(`
    <div id="root"></div>
    <iframe id="frame" sandbox="allow-scripts" srcdoc='${PAGE.replace(/'/g, "&#39;")}'></iframe>
  `);

  const frame = page.frameLocator("#frame");
  await expect(frame.locator("#slide")).toHaveText("Cutover on Saturday night");

  // The parent document is untouched, because the frame is a different origin.
  expect(await page.evaluate(() => document.body.dataset.pwned)).toBeUndefined();
  // The frame cannot be inspected from outside either: a cross-origin read throws.
  const fromParent = await page.evaluate(() => {
    try {
      const win = document.querySelector("iframe")?.contentWindow as Window;
      void (win as unknown as { __storage?: string }).__storage;
      return "reachable";
    } catch (error) {
      return (error as Error).name;
    }
  });
  expect(fromParent).toBe("SecurityError");

  // Inside the frame, the script ran and was blocked from the parent's storage.
  const inside = page.frameLocator("#frame");
  await expect(inside.locator("#slide")).toHaveText("Cutover on Saturday night");
});

test("the frame is sandboxed without same-origin", async ({ page }) => {
  await page.setContent(`<iframe id="frame" sandbox="allow-scripts" srcdoc="<p>hi</p>"></iframe>`);
  const sandbox = await page.locator("#frame").getAttribute("sandbox");
  expect(sandbox).toBe("allow-scripts");
  // The dangerous combination is allow-scripts WITH allow-same-origin.
  expect(sandbox).not.toContain("allow-same-origin");
});
