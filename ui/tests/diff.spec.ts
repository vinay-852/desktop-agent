// The history comparison must never rely on colour alone.
import { expect, test } from "@playwright/test";
import { note, openNotes, route, signIn } from "./harness";

test("added and removed lines carry a marker and an accessible label", async ({ page }) => {
  await signIn(page);
  await route(page, "/api/v1/notes", { kind: "json", body: { items: [note()], count: 1 } });
  await route(page, "/api/v1/notes/nte_1/history", {
    kind: "json",
    body: {
      items: [
        // Newest first: the current version, then an older one to compare.
        { version: 2, change_kind: "update", changed_at: "2026-03-02T09:00:00Z", before: null, after: { body: "Window\nSaturday 22:00\nRollback", title: "Alpha migration" } },
        { version: 1, change_kind: "create", changed_at: "2026-03-01T09:00:00Z", before: null, after: { body: "Window\nSaturday 20:00\nRollback", title: "Alpha migration" } },
      ],
      count: 2,
    },
  });
  await openNotes(page);
  await page.getByRole("button", { name: /Alpha migration/ }).click();
  // The editor is a contenteditable document, not a text input.
  await page.getByRole("textbox", { name: "Note body" }).click();
  await page.getByRole("button", { name: "History" }).click();

  const diff = page.getByLabel("Comparison");
  await expect(diff).toBeVisible();
  // The removed line is marked with a sign, not only a colour.
  await expect(diff.locator(".diff-removed")).toContainText("−");
  await expect(diff.locator(".diff-removed")).toContainText("Saturday 20:00");
  await expect(diff.locator(".diff-added")).toContainText("+");
  await expect(diff.locator(".diff-added")).toContainText("Saturday 22:00");
  // And it is announced as such.
  await expect(diff.getByText("removed line:")).toBeAttached();
  await expect(diff.getByText("added line:")).toBeAttached();
});
