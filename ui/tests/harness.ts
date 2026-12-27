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

export type RouteReply =
  | { kind: "json"; status?: number; body: unknown; headers?: Record<string, string> }
  | { kind: "abort" }
  | { kind: "sequence"; replies: RouteReply[] };

// Serve a canned reply per call, so a retry can differ from the first attempt.
export async function route(
  page: Page,
  path: string,
  reply: RouteReply | RouteReply[],
): Promise<{ calls: () => number }> {
  const replies = Array.isArray(reply) ? reply : [reply];
  let calls = 0;
  await page.route(`**${path}*`, async (r) => {
    const current = replies[Math.min(calls, replies.length - 1)]!;
    calls += 1;
    if (current.kind === "abort") return r.abort("connectionrefused");
    if (current.kind === "json") {
      return r.fulfill({
        status: current.status ?? 200,
        json: current.body,
        headers: current.headers,
      });
    }
    return r.fulfill({ status: 200, json: {} });
  });
  return { calls: () => calls };
}

export function task(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: "tsk_1",
    title: "Send Alpha budget to Rohan",
    details: "",
    status: "open",
    priority: 1,
    project_id: "Alpha",
    due_at: new Date().toISOString(),
    completed_at: null,
    created_at: "2026-03-01T09:00:00Z",
    updated_at: "2026-03-01T09:00:00Z",
    deleted_at: null,
    version: 3,
    ...overrides,
  };
}

export function note(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: "nte_1",
    title: "Alpha migration",
    body: "Window\nSaturday 22:00\nRollback",
    project_id: null,
    created_at: "2026-03-01T09:00:00Z",
    updated_at: "2026-03-01T09:00:00Z",
    deleted_at: null,
    version: 2,
    pinned: false,
    ...overrides,
  };
}

export async function openTasks(page: Page) {
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
}

export async function openNotes(page: Page) {
  await page.getByRole("button", { name: "Notes", exact: true }).click();
}

export async function signIn(page: Page) {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).waitFor();
}

/**
 * Register mock routes in the order Playwright actually resolves them.
 *
 * Playwright matches the MOST RECENTLY registered route, so a broad pattern
 * registered after a specific one shadows it. That has produced silent, flaky
 * test failures three times in this suite, so routes are now always registered
 * by ascending specificity: the shortest pattern first, the longest last.
 */
export async function mockRoutes(
  page: Page,
  routes: Record<string, { status?: number; body: unknown } | ((r: import("@playwright/test").Route) => Promise<unknown>)>,
): Promise<void> {
  const patterns = Object.keys(routes).sort((a, b) => a.length - b.length);
  for (const pattern of patterns) {
    const reply = routes[pattern]!;
    if (typeof reply === "function") {
      await page.route(`**${pattern}`, reply);
    } else {
      await page.route(`**${pattern}`, (r) =>
        r.fulfill({ status: reply.status ?? 200, json: reply.body }),
      );
    }
  }
}

/** The order `mockRoutes` uses, exported so a test can assert the invariant. */
export function routeOrder(patterns: string[]): string[] {
  return [...patterns].sort((a, b) => a.length - b.length);
}
