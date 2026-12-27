// Completeness of the diagrams: every node drawn, every connection drawn, and the
// graph in the UI matching the graph the backend runs.
import { expect, test } from "@playwright/test";
import { graphFor, WORKFLOW_GRAPHS } from "../src/lib/graphs";
import { mockBackend, setToken } from "./harness";

test("every backend node is on the canvas", () => {
  // Mirrored from workflows/graphs.py; a change there must change this list.
  const expected: Record<string, string[]> = {
    meeting: ["segment", "extract_actions", "extract_decisions", "create_tasks", "summarise", "end"],
    presentation: ["gather", "outline", "render", "end"],
    email: ["gather", "draft", "end"],
  };
  for (const [kind, nodes] of Object.entries(expected)) {
    const graph = graphFor(kind)!;
    expect(graph.nodes.map((n) => n.id).sort(), kind).toEqual([...nodes].sort());
  }
});

test("every edge points at a node that exists", () => {
  for (const graph of WORKFLOW_GRAPHS) {
    const ids = new Set(graph.nodes.map((n) => n.id));
    for (const edge of graph.edges) {
      expect(ids.has(edge.from), `${graph.kind}: ${edge.from}`).toBe(true);
      expect(ids.has(edge.to), `${graph.kind}: ${edge.to}`).toBe(true);
    }
  }
});

test("every node except the end is reachable from a start", () => {
  for (const graph of WORKFLOW_GRAPHS) {
    const outgoing = new Map<string, string[]>();
    for (const edge of graph.edges) {
      outgoing.set(edge.from, [...(outgoing.get(edge.from) ?? []), edge.to]);
    }
    const targets = new Set(graph.edges.map((e) => e.to));
    const roots = graph.nodes.filter((n) => !targets.has(n.id) && n.id !== "end");
    const seen = new Set<string>();
    const walk = (id: string) => {
      if (seen.has(id)) return;
      seen.add(id);
      for (const next of outgoing.get(id) ?? []) walk(next);
    };
    roots.forEach((root) => walk(root.id));
    // `end` is a target, not a root, so it is reached by the walk rather than
    // starting one; every node must still be visited.
    const allIds: string[] = graph.nodes.map((n) => n.id);
    allIds.sort();
    const visited: string[] = Array.from(seen);
    visited.sort();
    expect(visited.join(","), graph.kind).toBe(allIds.join(","));
  }
});

test("every node can reach the end", () => {
  for (const graph of WORKFLOW_GRAPHS) {
    const outgoing = new Map<string, string[]>();
    for (const edge of graph.edges) {
      outgoing.set(edge.from, [...(outgoing.get(edge.from) ?? []), edge.to]);
    }
    const reachesEnd = (id: string, seen = new Set<string>()): boolean => {
      if (id === "end") return true;
      if (seen.has(id)) return false;
      seen.add(id);
      return (outgoing.get(id) ?? []).some((next) => reachesEnd(next, seen));
    };
    for (const node of graph.nodes) {
      expect(reachesEnd(node.id), `${graph.kind}: ${node.id} cannot reach the end`).toBe(true);
    }
  }
});

test("the canvas draws every node and every edge", async ({ page }) => {
  await mockBackend(page, { kind: "ok" });
  await setToken(page);
  await page.route("**/api/v1/workflows/runs**", (r) =>
    r.fulfill({ status: 200, json: { items: [], count: 0 } }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Workflows", exact: true }).click();

  const graph = graphFor("meeting")!;
  await expect(page.locator(".react-flow__node")).toHaveCount(graph.nodes.length);
  await expect(page.locator(".react-flow__edge")).toHaveCount(graph.edges.length);
  // And the same graph is readable as a table.
  await expect(page.locator(".links-table tbody tr")).toHaveCount(graph.edges.length);
  await expect(page.locator(".step-buttons button")).toHaveCount(graph.nodes.length);
});
