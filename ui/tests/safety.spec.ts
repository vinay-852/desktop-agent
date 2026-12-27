// Safety: the safe action has focus, dry run changes the wording everywhere, the
// audit banner is independent of what is loaded, and erase needs the exact phrase.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";

const APPROVAL = {
  id: "apr_1",
  assistant: "Calendar assistant",
  action: "send 3 calendar invites",
  args: { to: "Rohan, Neha, Ahmed", when: "Thu 5 Mar 15:00 IST" },
  reason: "R3 · Sending to other people needs approval",
  status: "pending",
  conversation_id: null,
  result: null,
  created_at: new Date().toISOString(),
  decided_at: null,
};

async function openApprovals(page: import("@playwright/test").Page, items = [APPROVAL]) {
  await signIn(page);
  await page.route("**/api/v1/approvals", (r) => r.fulfill({ status: 200, json: { items, count: items.length } }));
  await page.getByRole("button", { name: "Approvals", exact: true }).click();
}

test("an approval shows what, why and the arguments", async ({ page }) => {
  await openApprovals(page);
  await page.getByRole("button", { name: "Review" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("Calendar assistant wants to send 3 calendar invites");
  await expect(dialog).toContainText("Sending to other people needs approval");
  await expect(dialog).toContainText("Rohan, Neha, Ahmed");
});

test("the dialog opens focused on the safe action", async ({ page }) => {
  await openApprovals(page);
  await page.getByRole("button", { name: "Review" }).click();
  // Deny is the safe action and must hold focus when the dialog opens.
  await expect(page.getByRole("button", { name: "Deny" })).toBeFocused();
});

test("an approval expires visibly and counts as a denial", async ({ page }) => {
  const old = { ...APPROVAL, created_at: new Date(Date.now() - 10 * 60 * 1000).toISOString() };
  await openApprovals(page, [old]);
  await expect(page.getByText("Expired · counted as Deny")).toBeVisible();
});

test("denying posts to the reject endpoint", async ({ page }) => {
  await openApprovals(page);
  const calls: string[] = [];
  await page.route("**/api/v1/approvals/apr_1/reject", (r) => {
    calls.push(r.request().method());
    return r.fulfill({ status: 200, json: { ...APPROVAL, status: "rejected" } });
  });
  await page.getByRole("button", { name: "Review" }).click();
  await page.getByRole("button", { name: "Deny" }).click();
  await expect.poll(() => calls.length).toBe(1);
  expect(calls[0]).toBe("POST");
});

test("dry run shows its banner on every screen and changes the approval wording", async ({ page }) => {
  await openApprovals(page);
  await page.getByLabel("Dry run").check();

  // The banner is global, not per screen.
  await expect(page.getByText("Dry run is on. Nothing will be changed.")).toBeVisible();
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  await expect(page.getByText("Dry run is on. Nothing will be changed.")).toBeVisible();

  await page.getByRole("button", { name: "Approvals", exact: true }).click();
  await page.getByRole("button", { name: "Review" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("Would do");
  await expect(page.getByRole("button", { name: "Preview as a dry run" })).toBeVisible();
});

test("the dry-run banner can be turned off from any screen", async ({ page }) => {
  await openApprovals(page);
  await page.getByLabel("Dry run").check();
  await page.getByRole("button", { name: "Turn off" }).click();
  await expect(page.getByText("Dry run is on. Nothing will be changed.")).toHaveCount(0);
});

const VERIFIED = { valid: true, entries: 1284 };
const BROKEN = { valid: false, entries: 1284, broken_at: 802, reason: "hash does not match" };

async function openAudit(page: import("@playwright/test").Page, verify: unknown) {
  await signIn(page);
  await page.route("**/api/v1/audit**", (r) =>
    r.fulfill({
      status: 200,
      json: {
        count: 1,
        items: [
          { id: 1, seq: 1, at: "2026-03-03T21:14:08Z", actor: "calendar", action: "event.move", target: "Alpha sync", outcome: "ok", detail: "{}", prev_hash: "", hash: "abc" },
        ],
      },
    }),
  );
  await page.route("**/api/v1/audit/verify", (r) => r.fulfill({ status: 200, json: verify }));
  await page.getByRole("button", { name: "Audit", exact: true }).click();
}

test("a clean chain reports what was checked", async ({ page }) => {
  await openAudit(page, VERIFIED);
  await page.getByRole("button", { name: "Verify log" }).click();
  await expect(page.getByText(/Verified — 1284 entries checked/)).toBeVisible();
});

test("a broken chain names the entry that changed", async ({ page }) => {
  await openAudit(page, BROKEN);
  await page.getByRole("button", { name: "Verify log" }).click();
  await expect(page.getByRole("alert")).toContainText("entry 802 was changed");
});

test("erase stays disabled until the exact phrase is typed", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/alerts*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.route("**/api/v1/data/summary*", (r) => r.fulfill({ status: 200, json: { tasks: 143, notes: 86 } }));
  await page.getByRole("button", { name: "Rules", exact: true }).click();

  const erase = page.getByRole("button", { name: "Erase everything" });
  await expect(erase).toBeDisabled();

  await page.getByLabel(/Type/).fill("delete everything");
  await expect(erase).toBeDisabled();

  await page.getByLabel(/Type/).fill("DELETE EVERYTHING");
  await expect(erase).toBeEnabled();
});

test("erase posts the phrase the backend expects", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/alerts*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.route("**/api/v1/data/summary*", (r) => r.fulfill({ status: 200, json: {} }));
  const bodies: string[] = [];
  await page.route("**/api/v1/data/delete", async (r) => {
    bodies.push(r.request().postData() ?? "");
    return r.fulfill({ status: 200, json: { removed: {} } });
  });
  await page.getByRole("button", { name: "Rules", exact: true }).click();
  await page.getByLabel(/Type/).fill("DELETE EVERYTHING");
  await page.getByRole("button", { name: "Erase everything" }).click();
  await expect.poll(() => bodies.length).toBe(1);
  expect(JSON.parse(bodies[0]!)).toEqual({ confirm: "DELETE EVERYTHING" });
});

test("redacted tokens are labelled, not colour-coded", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/v1/alerts*", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.route("**/api/v1/data/summary*", (r) => r.fulfill({ status: 200, json: {} }));
  await page.getByRole("button", { name: "Rules", exact: true }).click();

  await expect(page.getByText("The model saw")).toBeVisible();
  await expect(page.getByText("(hidden personal detail)").first()).toBeAttached();
});
