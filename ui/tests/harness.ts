import type { Page } from "@playwright/test";

export type Backend =
  | { kind: "ok" }
  | { kind: "unauthorized" }
  | { kind: "unreachable" }
  | { kind: "error"; code: string; message: string };

const HEALTH = {
  status: "ok",
  app_version: "0.1.0",
  api_version: "v1",
  schema_version: "3",
};

// One place that decides how the backend behaves, so every test states its
// scenario instead of repeating route code.
export async function mockBackend(page: Page, backend: Backend): Promise<void> {
  await page.route("**/api/v1/health", async (route) => {
    switch (backend.kind) {
      case "ok":
        return route.fulfill({ status: 200, json: HEALTH });
      case "unauthorized":
        return route.fulfill({
          status: 401,
          json: { error: { code: "unauthorized", message: "Missing or wrong token." } },
        });
      case "unreachable":
        return route.abort("connectionrefused");
      case "error":
        return route.fulfill({
          status: 500,
          json: { error: { code: backend.code, message: backend.message } },
        });
    }
  });
}

export async function setToken(page: Page, token = "test-token"): Promise<void> {
  await page.addInitScript((value) => {
    sessionStorage.setItem("lumi.token", value);
  }, token);
}
