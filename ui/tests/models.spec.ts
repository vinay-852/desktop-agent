// Models and cost screens, and the rendering of model output in chat.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";

const MODELS = {
  default: "gpt-4o",
  fallbacks: ["claude-sonnet"],
  items: [
    { name: "gpt-4o", provider: "OpenAI", model_id: "gpt-4o", base_url: "", input_price: 2.5, output_price: 10, context_window: 128000, strength: 3, enabled: true, kind: "chat", key_configured: true },
    { name: "claude-sonnet", provider: "Anthropic", model_id: "claude-sonnet", base_url: "", input_price: 3, output_price: 15, context_window: 200000, strength: 3, enabled: true, kind: "chat", key_configured: true },
    { name: "llama-3-8b", provider: "Local", model_id: "llama", base_url: "", input_price: 0, output_price: 0, context_window: 8000, strength: 1, enabled: false, kind: "chat", key_configured: false },
  ],
};

async function openModels(page: import("@playwright/test").Page) {
  await signIn(page);
  await page.route("**/api/v1/models*", (r) => r.fulfill({ status: 200, json: MODELS }));
  await page.getByRole("button", { name: "Models", exact: true }).click();
}

test("the models table shows prices, role and status without colour alone", async ({ page }) => {
  await openModels(page);
  await expect(page.getByRole("rowheader", { name: "gpt-4o" })).toBeVisible();
  await expect(page.getByText("$2.50")).toBeVisible();
  await expect(page.getByText("$10.00")).toBeVisible();
  await expect(page.getByText("Default", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Fallback", { exact: false }).first()).toBeVisible();
  // A disabled model says so in words.
  await expect(page.getByText("Disabled")).toBeVisible();
});

test("a disabled model cannot become the default and the reason is shown", async ({ page }) => {
  await openModels(page);
  await page.route("**/api/v1/default-model", (r) =>
    r.fulfill({
      status: 409,
      json: { error: { code: "model_disabled", message: "model 'llama-3-8b' is disabled" } },
    }),
  );
  await page.getByRole("button", { name: "Make default" }).first().click();
  await expect(page.getByRole("alert")).toContainText("Cannot make that model the default");
  await expect(page.getByRole("alert")).toContainText("is disabled");
});

test("the fallback order is listed", async ({ page }) => {
  await openModels(page);
  await expect(page.locator(".fallback-order li")).toHaveText(["claude-sonnet"]);
});

const TOTALS = {
  calls: 21, failed: 3, tokens_in: 4100, tokens_out: 2200, cost_usd: 0.42,
  by_model: [
    { model: "claude-sonnet", calls: 6, cost_usd: 0.28 },
    { model: "gpt-4o", calls: 15, cost_usd: 0.14 },
  ],
};

const CALLS = {
  count: 2,
  items: [
    { id: 2, model: "claude-sonnet", provider: "Anthropic", status: "ok", attempt: 2, error_kind: null, error: null, tokens_in: 300, tokens_out: 112, cost_usd: 0.006, duration_ms: 3100, usage_estimated: false, conversation_id: null, assistant: "chat", created_at: "2026-03-03T21:05:00Z" },
    { id: 1, model: "gpt-4o", provider: "OpenAI", status: "failed", attempt: 1, error_kind: "timeout", error: "timed out after 20 s", tokens_in: 0, tokens_out: 0, cost_usd: 0, duration_ms: 20000, usage_estimated: false, conversation_id: null, assistant: "chat", created_at: "2026-03-03T21:04:00Z" },
  ],
};

async function openCost(page: import("@playwright/test").Page) {
  await signIn(page);
  await page.route("**/api/v1/costs*", (r) => r.fulfill({ status: 200, json: TOTALS }));
  await page.route("**/api/v1/llm/calls*", (r) => r.fulfill({ status: 200, json: CALLS }));
  await page.getByRole("button", { name: "Usage & cost", exact: true }).click();
}

test("cost shows totals and per-message prices at four decimals", async ({ page }) => {
  await openCost(page);
  await expect(page.locator(".stat").nth(0)).toContainText("21");
  await expect(page.locator(".stat").filter({ hasText: "Cost" })).toContainText("$0.42");
  await expect(page.getByText("$0.006")).toBeVisible();
});

test("every chart carries a title and a text summary", async ({ page }) => {
  await openCost(page);
  const figure = page.locator(".chart");
  await expect(figure).toHaveAttribute("aria-label", "Cost by model");
  // The summary is present as text, not only as pixels.
  await expect(figure.locator("figcaption").getByText(/models used, total/)).toBeVisible();
});

test("failed calls are listed with what was tried and why", async ({ page }) => {
  await openCost(page);
  const panel = page.getByRole("alert");
  await expect(panel).toContainText("Some calls did not answer");
  await expect(panel).toContainText("timeout");
  await expect(panel).toContainText("Nothing was changed");
});
