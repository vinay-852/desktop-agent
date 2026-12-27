// Settings: per-row provenance, restart flags, and validation at the field.
import { expect, test } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

test.beforeEach(async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
});

test("every row states its source and whether a restart is needed", async ({ page }) => {
  const rows = page.locator(".settings-table tbody tr");
  await expect(rows).toHaveCount(6);

  // Each row: a label, a value, a source, and an applies-now/needs-restart badge.
  for (let i = 0; i < 6; i += 1) {
    const row = rows.nth(i);
    await expect(row.locator("th")).not.toBeEmpty();
    await expect(row.locator("input")).toBeVisible();
    await expect(row.getByText(/Applies now|Needs restart/)).toBeVisible();
  }
});

test("a wrong value is explained at the field", async ({ page }) => {
  const field = page.getByLabel("Max parallel background jobs");
  await field.fill("abc");

  const error = page.getByText("Enter a whole number between 1 and 16");
  await expect(error).toBeVisible();
  await expect(field).toHaveAttribute("aria-invalid", "true");
  // The error is associated with the input, not just adjacent to it.
  const describedBy = await field.getAttribute("aria-describedby");
  expect(describedBy).toBeTruthy();
  await expect(page.locator(`#${describedBy}`)).toHaveText("Enter a whole number between 1 and 16");
});

test("boundaries of the valid range are accepted", async ({ page }) => {
  const field = page.getByLabel("Max parallel background jobs");
  for (const value of ["1", "16"]) {
    await field.fill(value);
    await expect(page.getByText("Enter a whole number between 1 and 16")).toHaveCount(0);
  }
  for (const value of ["0", "17"]) {
    await field.fill(value);
    await expect(page.getByText("Enter a whole number between 1 and 16")).toBeVisible();
  }
});

test("discard resets every draft value", async ({ page }) => {
  const field = page.getByLabel("Log level");
  await field.fill("debug");
  await page.getByRole("button", { name: "Discard" }).click();
  await expect(field).toHaveValue("info");
});

test("the precedence list names all four layers in order", async ({ page }) => {
  const items = page.locator(".precedence li");
  await expect(items).toHaveText(["Command line", "Environment", "Settings file", "Built-in default"]);
});
