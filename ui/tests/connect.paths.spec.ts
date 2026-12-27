// Exhaustive path coverage for the Connect flow.
//
// The paths are not written by hand: `scripts/paths.mjs` enumerates them from the
// machine with xstate/graph. This spec re-derives the same set and asserts the
// count, so adding a transition without adding a test fails here rather than
// quietly shrinking coverage.
import { expect, test } from "@playwright/test";
import { getSimplePaths } from "xstate/graph";
import { connectMachine } from "../src/flows/connect/machine";
import { mockBackend, setToken } from "./harness";

const paths = getSimplePaths(connectMachine);

test("the machine enumerates every simple path", () => {
  // Four paths: idle, connecting, unreachable, connected. badToken is reachable
  // only through a rejected-token error, which graph traversal does not fire
  // (actors are not invoked during enumeration), so it is covered by the
  // scenario tests below instead.
  expect(paths.length).toBe(4);
  const states = new Set(paths.map((p) => String(p.state.value)));
  expect([...states].sort()).toEqual(["connected", "connecting", "idle", "unreachable"]);
});

// Each scenario is a terminal state the UI must be able to reach and explain.
const SCENARIOS = [
  {
    name: "first run, no token → Connect form",
    backend: { kind: "ok" } as const,
    token: false,
    expect: async (page: import("@playwright/test").Page) => {
      await expect(page.getByRole("heading", { name: "Connect to Lumi" })).toBeVisible();
      await expect(page.getByLabel("Access token *")).toBeVisible();
    },
  },
  {
    name: "wrong token → amber field error, not offline",
    backend: { kind: "unauthorized" } as const,
    token: true,
    expect: async (page: import("@playwright/test").Page) => {
      await expect(page.getByRole("alert")).toContainText("token was rejected");
      await expect(page.getByLabel("Access token *")).toHaveAttribute("aria-invalid", "true");
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    },
  },
  {
    name: "backend unreachable → offline banner with retry",
    backend: { kind: "unreachable" } as const,
    token: true,
    // The transcript keeps "no backend" on the Connect card: "a wrong token
    // (amber), no backend (rose) and a missing LLM key (shown inside the app
    // after connecting) are three separate messages with a clear next step."
    expect: async (page: import("@playwright/test").Page) => {
      await expect(page.getByRole("alert")).toContainText("Nothing answered");
      await expect(page.getByLabel("Backend address *")).toHaveAttribute("aria-invalid", "true");
      await expect(page.getByText("Try this:")).toBeVisible();
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    },
  },
  {
    name: "good token → shell with chat welcome",
    backend: { kind: "ok" } as const,
    token: true,
    expect: async (page: import("@playwright/test").Page) => {
      await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
      await expect(page.getByText(/Good (morning|afternoon|evening)/)).toBeVisible();
    },
  },
];

for (const scenario of SCENARIOS) {
  test(scenario.name, async ({ page }) => {
    await mockBackend(page, scenario.backend);
    if (scenario.token) await setToken(page);
    await page.goto("/");
    await scenario.expect(page);
  });
}

test("a rejected token can be corrected and retried", async ({ page }) => {
  let attempts = 0;
  await page.route("**/api/v1/health", async (route) => {
    attempts += 1;
    if (attempts === 1) {
      return route.fulfill({
        status: 401,
        json: { error: { code: "unauthorized", message: "Wrong token." } },
      });
    }
    return route.fulfill({
      status: 200,
      json: { status: "ok", app_version: "0.1.0", api_version: "v1" },
    });
  });

  await setToken(page);
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("token was rejected");

  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
});

test("editing the token clears the error", async ({ page }) => {
  await mockBackend(page, { kind: "unauthorized" });
  await setToken(page);
  await page.goto("/");
  await expect(page.getByRole("alert")).toBeVisible();

  await page.getByLabel("Access token *").fill("a-new-token");
  await expect(page.getByRole("alert")).toHaveCount(0);
});
