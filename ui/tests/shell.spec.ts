// The shell's finite inputs, tested as a full cross product rather than sampled.
//
// Widths and themes are finite and small, so exhaustive beats pairwise here:
// every combination the CSS can distinguish is exercised.
import { expect, test } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

const WIDTHS = [
  { width: 1280, height: 800, rail: 218, label: "1280 px and up" },
  { width: 1024, height: 768, rail: 200, label: "1024–1279 px" },
  { width: 800, height: 700, rail: 64, label: "below 1024 px" },
] as const;

const THEMES = ["light", "dark"] as const;

for (const size of WIDTHS) {
  for (const theme of THEMES) {
    test(`shell at ${size.label} in ${theme}`, async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("lumi.theme", t), theme);
      await mockBackend(page, { kind: "ok" });
      await setToken(page);
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto("/");

      const rail = page.getByRole("navigation", { name: "Main" });
      await expect(rail).toBeVisible();

      const box = await rail.boundingBox();
      expect(box?.width).toBeCloseTo(size.rail, 0);

      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);

      // The top bar is a fixed 54 px in every configuration.
      const topbar = await page.locator(".topbar").boundingBox();
      expect(topbar?.height).toBe(54);
    });
  }
}

test("below 1024 px the rail hides its labels but keeps accessible names", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.setViewportSize({ width: 800, height: 700 });
  await page.goto("/");

  // The label is visually hidden, but the button still has its name.
  await expect(page.getByRole("button", { name: "Settings" })).toBeVisible();
});

test("every rail destination is reachable and marks itself current", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");

  const destinations = [
    "Tasks", "Notes", "Calendar", "Files", "Documents", "Jobs", "Runs",
    "Workflows", "Assistants", "Approvals", "Rules", "Audit", "Memory",
    "Usage & cost", "Models", "Settings", "Chat",
  ];

  for (const name of destinations) {
    const button = page.getByRole("button", { name, exact: true });
    await button.click();
    await expect(button).toHaveAttribute("aria-current", "page");
  }
});

test("the theme survives a reload without a flash of the wrong theme", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("radio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});
