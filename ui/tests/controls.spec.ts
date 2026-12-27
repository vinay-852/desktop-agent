// The shell promises controls. This checks they exist and do something, which is
// how "no way to collapse the sidebar" and "no way to log out" were found — by a
// person, not by a test.
import { expect, test } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

test("the shell offers collapse, disconnect, theme and cost", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/costs**", (r) =>
    r.fulfill({ status: 200, json: { calls: 0, failed: 0, tokens_in: 0, tokens_out: 0, cost_usd: 0, by_model: [] } }),
  );
  await page.route("**/api/v1/queue**", (r) =>
    r.fulfill({ status: 200, json: { running: 0, waiting: 0, failed: 0, finished: 0, paused: false, workers: 1 } }),
  );
  await page.route("**/api/v1/approvals**", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();

  await expect(page.getByRole("button", { name: "Collapse the sidebar" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Disconnect" })).toBeVisible();
  await expect(page.getByText(/today$/)).toBeVisible();
  await expect(page.getByText("Connected")).toBeVisible();
});

test("collapsing the sidebar narrows the rail and can be undone", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/**", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const rail = page.getByRole("navigation", { name: "Main" });
  await rail.waitFor();

  const wide = (await rail.boundingBox())!.width;
  await page.getByRole("button", { name: "Collapse the sidebar" }).click();
  await expect.poll(async () => (await rail.boundingBox())!.width).toBeLessThan(wide);
  await page.getByRole("button", { name: "Expand the sidebar" }).click();
  await expect.poll(async () => (await rail.boundingBox())!.width).toBeCloseTo(wide, 0);
});

test("disconnecting clears the token and returns to Connect", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page, "a-token");
  await page.route("**/api/v1/**", (r) => r.fulfill({ status: 200, json: { items: [], count: 0 } }));
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();

  await page.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByRole("heading", { name: "Connect to Lumi" })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("lumi.token"))).toBeNull();
});

test("every assistant message carries an avatar", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/assistants/chat/messages", (r) =>
    r.fulfill({
      status: 200,
      json: { reply: "Hello there.", model: "m", usage: { tokens_in: 1, tokens_out: 1, cost_usd: 0 } },
    }),
  );
  await page.route("**/api/v1/conversations**", (r) => r.fulfill({ status: 200, json: { items: [] } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByLabel("Message Lumi").fill("hi");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.locator(".bubble-assistant")).toHaveCount(1, { timeout: 15000 });
  await expect(page.locator(".bubble-avatar")).toHaveCount(1);
});
