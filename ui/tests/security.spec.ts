// The token must never leave session storage. These are the assertions the M1
// plan names explicitly.
import { expect, test } from "@playwright/test";
import { mockBackend, setToken } from "./harness";

const SECRET = "super-secret-token-123";

test("the token never appears in the URL or the document title", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page, SECRET);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();

  expect(page.url()).not.toContain(SECRET);
  expect(await page.title()).not.toContain(SECRET);
});

test("the token is sent as a bearer header and not in the query string", async ({ page }) => {
  const seen: { url: string; auth?: string }[] = [];
  await page.route("**/api/v1/health", async (route) => {
    seen.push({ url: route.request().url(), auth: route.request().headers()["authorization"] });
    return route.fulfill({ status: 200, json: { status: "ok", app_version: "0", api_version: "v1" } });
  });
  await setToken(page, SECRET);
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();

  expect(seen).not.toHaveLength(0);
  for (const request of seen) {
    expect(request.url).not.toContain(SECRET);
    expect(request.auth).toBe(`Bearer ${SECRET}`);
  }
});

test("no request leaves for a host other than the app and its own API", async ({ page }) => {
  const external: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (!["127.0.0.1", "localhost"].includes(url.hostname)) external.push(request.url());
  });

  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();

  expect(external, `requests left the machine: ${external.join(", ")}`).toEqual([]);
});
