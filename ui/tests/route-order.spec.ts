// A guard on the rule that has bitten this suite three times: Playwright matches
// the most recently registered route, so a broad mock shadows a specific one.
import { expect, test } from "@playwright/test";
import { mockRoutes, routeOrder } from "./harness";

test("mockRoutes registers the shortest pattern first", () => {
  const patterns = [
    "/api/v1/memories/conflicts",
    "/api/v1/memories",
    "/api/v1/memories/conflicts/1/resolve",
  ];
  expect(routeOrder(patterns)).toEqual([
    "/api/v1/memories",
    "/api/v1/memories/conflicts",
    "/api/v1/memories/conflicts/1/resolve",
  ]);
});

test("a specific route wins over a broad one when registered through mockRoutes", async ({ page }) => {
  await page.route("**/", (r) => r.fulfill({ status: 200, contentType: "text/html", body: "<html><body>ok</body></html>" }));
  await mockRoutes(page, {
    "/api/v1/things": { body: { kind: "broad" } },
    "/api/v1/things/specific": { body: { kind: "specific" } },
  });
  await page.goto("/");

  const result = await page.evaluate(async () => {
    const broad = await (await fetch("/api/v1/things")).json();
    const specific = await (await fetch("/api/v1/things/specific")).json();
    return { broad: broad.kind, specific: specific.kind };
  });

  expect(result.specific).toBe("specific");
  expect(result.broad).toBe("broad");
});
