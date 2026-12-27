import { defineConfig, devices } from "@playwright/test";

// The UI is a browser app over the loopback API. The dev server proxies /api, and
// each test mocks the backend at the network layer so the suite needs no Python
// process and stays deterministic.
export default defineConfig({
  testDir: "./tests",
  // Files run in parallel; tests inside a file do not. Several specs mutate
  // shared app state (the dry-run store, the selected record) and a fully
  // parallel run made them interfere.
  fullyParallel: false,
  workers: process.env.CI ? 2 : 4,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI ? "line" : [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5173",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
