// Files: only the allowed folders are reachable, and a refusal is explained.
import { expect, test } from "@playwright/test";
import { signIn } from "./harness";

const WORKSPACES = {
  items: [
    { name: "alpha", path: "/home/me/Work/Alpha" },
    { name: "beacon", path: "/home/me/Work/Beacon" },
  ],
};

const LISTING = {
  workspace: "alpha",
  path: "",
  items: [
    { name: "Reports", type: "dir", size: 4096, modified: "2026-03-01T09:10:00Z" },
    { name: "Alpha budget v3.xlsx", type: "file", size: 65536, modified: "2026-03-03T09:00:00Z" },
    { name: "Risks.md", type: "file", size: 6144, modified: "2026-03-01T09:00:00Z" },
  ],
};

type Reply =
  | { kind: "json"; status?: number; body: unknown }
  | ((r: import("@playwright/test").Route) => Promise<unknown>);

// Every route is registered before the click that triggers it: a route added
// afterwards misses the first request.
async function openFiles(page: import("@playwright/test").Page, files: Reply) {
  await signIn(page);
  await page.route("**/api/v1/workspaces*", (r) => r.fulfill({ status: 200, json: WORKSPACES }));
  if (typeof files === "function") {
    await page.route("**/api/v1/files*", files);
  } else {
    await page.route("**/api/v1/files*", (r) =>
      r.fulfill({ status: files.status ?? 200, json: files.body }),
    );
  }
  await page.getByRole("button", { name: "Files", exact: true }).click();
}

test("only the allowed folders are listed", async ({ page }) => {
  await openFiles(page, { kind: "json", body: LISTING });
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();

  await expect(page.getByText("Folders Lumi may use")).toBeVisible();
  await expect(page.locator(".folders").getByRole("button", { name: /alpha/ })).toBeVisible();
  await expect(page.locator(".folders").getByRole("button", { name: /beacon/ })).toBeVisible();
  await expect(page.getByText(/Anything outside these folders is out of reach/)).toBeVisible();
});

test("a folder shows its children with size and modified time", async ({ page }) => {
  await openFiles(page, { kind: "json", body: LISTING });
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();

  await expect(page.getByRole("button", { name: /Reports/ })).toBeVisible();
  await expect(page.getByText("64 KB")).toBeVisible();
  // A file is a button now: clicking it opens the preview beside the list.
  await expect(page.getByRole("button", { name: /Alpha budget v3.xlsx/ })).toBeVisible();
});

test("opening a folder asks for the nested path", async ({ page }) => {
  const paths: string[] = [];
  await openFiles(page, (r) => {
    const url = new URL(r.request().url());
    paths.push(url.searchParams.get("path") ?? "");
    return r.fulfill({ status: 200, json: LISTING });
  });
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();
  await page.locator(".browser").getByRole("button", { name: /Reports/ }).click();

  await expect.poll(() => paths.at(-1)).toBe("Reports");
});

test("a path outside the workspace is refused with an explanation", async ({ page }) => {
  await openFiles(page, {
    kind: "json",
    status: 403,
    body: { error: { code: "path_not_allowed", message: "path leaves the workspace" } },
  });
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();

  await expect(page.getByText("That folder could not be opened")).toBeVisible();
  await expect(page.getByText(/path leaves the workspace/)).toBeVisible();
});

test("an empty folder says so", async ({ page }) => {
  await openFiles(page, { kind: "json", body: { workspace: "alpha", path: "", items: [] } });
  await page.locator(".folders").getByRole("button", { name: /alpha/ }).click();
  await expect(page.getByText("This folder is empty")).toBeVisible();
});
