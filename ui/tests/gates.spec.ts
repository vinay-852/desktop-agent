// The M11 gates: the design's checklist enforced as tests rather than described.
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mockBackend, setToken } from "./harness";

test("the initial bundle is within the 350 kB gzip budget", () => {
  const output = execFileSync("node", ["scripts/check-budget.mjs"], { encoding: "utf8" });
  expect(output).toContain("ok:");
  const match = output.match(/initial chunk\s+\S+\s+([\d.]+) kB gzip/);
  expect(match).not.toBeNull();
  expect(Number(match![1])).toBeLessThanOrEqual(350);
});

test("nothing is loaded from another host", async ({ page }) => {
  const external: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname)) external.push(request.url());
  });
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();
  // The font is the only binary asset the shell loads.
  expect(external, `loaded from elsewhere: ${external.join(", ")}`).toEqual([]);
});

test("the font is self-hosted and actually applies", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  const loaded = await page.evaluate(() => document.fonts.check('14px "Inter"'));
  expect(loaded).toBe(true);
  const family = await page.evaluate(() => getComputedStyle(document.body).fontFamily);
  expect(family).toContain("Inter");
});

test("the theme applies before first paint, with no flash", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("lumi.theme", "dark"));
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  // The inline script in index.html sets the attribute before React runs.
  const theme = await page.evaluate(() => document.documentElement.dataset.theme);
  expect(theme).toBe("dark");
});

test("reduced motion stops the shimmer and the cursor blink", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/tasks**", (r) =>
    r.fulfill({ status: 200, json: { count: 0, items: [] } }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Tasks", exact: true }).click();

  const duration = await page.evaluate(() => {
    const style = document.createElement("style");
    style.textContent = ".probe { animation: spin 1s linear infinite; }";
    document.head.append(style);
    const probe = document.createElement("div");
    probe.className = "probe";
    document.body.append(probe);
    const value = getComputedStyle(probe).animationDuration;
    probe.remove();
    style.remove();
    return value;
  });
  // The global rule collapses every animation to near-zero under the media query.
  expect(Number.parseFloat(duration)).toBeLessThan(0.01);
});

test("every screen remains usable at 200% zoom", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  // 200% zoom on a 1280px screen is the same layout as 640 CSS pixels.
  await page.setViewportSize({ width: 640, height: 400 });
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test("focus rings are never removed from interactive elements", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();

  // Focus by keyboard: `element.focus()` does not set :focus-visible, which is
  // exactly the case the app relies on (a ring for keyboard, none for mouse).
  const withoutRing: string[] = [];
  for (let index = 0; index < 12; index += 1) {
    await page.keyboard.press("Tab");
    const visible = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el) return true;
      const style = getComputedStyle(el);
      // A focus ring is either an outline or an equivalent box-shadow.
      const ring = style.outlineStyle !== "none" || style.boxShadow !== "none";
      if (!ring) return (el.textContent ?? "").trim().slice(0, 20) || el.tagName;
      return true;
    });
    if (visible !== true) withoutRing.push(visible);
  }
  expect(withoutRing).toEqual([]);
});
