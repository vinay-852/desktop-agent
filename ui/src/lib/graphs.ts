// The three workflows the backend actually runs, mirrored from
// src/desktop_assistant/workflows/graphs.py.
//
// There is no workflow-definition endpoint, so the graph is described here rather
// than fetched. The node names are the graph's real node ids, which is what run
// steps report, so a step in a run can be matched to a node on the canvas.

import type { GraphEdge, GraphNode, WorkflowGraph } from "./types";

const node = (id: string, label: string, kind: GraphNode["kind"]): GraphNode => ({ id, label, kind });

export const WORKFLOW_GRAPHS: WorkflowGraph[] = [
  {
    kind: "meeting",
    title: "Meeting notes",
    nodes: [
      node("segment", "Segment the transcript", "trigger"),
      node("extract_actions", "Extract actions", "assistant"),
      node("extract_decisions", "Extract decisions", "assistant"),
      node("create_tasks", "Create tasks", "assistant"),
      node("summarise", "Summarise", "assistant"),
      node("end", "End", "end"),
    ],
    edges: [
      { from: "segment", to: "extract_actions", kind: "normal" },
      { from: "segment", to: "extract_decisions", kind: "normal" },
      { from: "extract_actions", to: "create_tasks", kind: "normal" },
      { from: "extract_decisions", to: "create_tasks", kind: "normal" },
      { from: "create_tasks", to: "summarise", kind: "normal" },
      { from: "summarise", to: "end", kind: "normal" },
    ],
  },
  {
    kind: "presentation",
    title: "Presentation",
    nodes: [
      node("gather", "Gather the source", "trigger"),
      node("outline", "Outline the slides", "assistant"),
      node("render", "Render the HTML", "assistant"),
      node("end", "End", "end"),
    ],
    edges: [
      { from: "gather", to: "outline", kind: "normal" },
      { from: "outline", to: "render", kind: "normal" },
      { from: "render", to: "end", kind: "normal" },
    ],
  },
  {
    kind: "email",
    title: "Email draft",
    nodes: [
      node("gather", "Gather context", "trigger"),
      node("draft", "Draft the reply", "assistant"),
      node("end", "End", "end"),
    ],
    edges: [
      { from: "gather", to: "draft", kind: "normal" },
      { from: "draft", to: "end", kind: "normal" },
    ],
  },
];

export function graphFor(kind: string): WorkflowGraph | undefined {
  return WORKFLOW_GRAPHS.find((graph) => graph.kind === kind);
}

/** Steps that never reach the graph's end, which is a real problem to report. */
export function validate(graph: WorkflowGraph): { nodeId: string; message: string }[] {
  const issues: { nodeId: string; message: string }[] = [];
  const outgoing = new Set(graph.edges.map((edge) => edge.from));
  for (const item of graph.nodes) {
    if (item.kind === "end") continue;
    if (!outgoing.has(item.id)) {
      issues.push({ nodeId: item.id, message: `${item.label} has no step after it.` });
    }
  }
  return issues;
}

/** Layered positions, so the graph reads left to right without a layout engine. */
export function layout(graph: WorkflowGraph): Map<string, { x: number; y: number }> {
  const depth = new Map<string, number>();
  const incoming = new Map<string, string[]>();
  for (const edge of graph.edges) {
    incoming.set(edge.to, [...(incoming.get(edge.to) ?? []), edge.from]);
  }
  const resolve = (id: string, seen = new Set<string>()): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (seen.has(id)) return 0;
    seen.add(id);
    const parents = incoming.get(id) ?? [];
    const value = parents.length === 0 ? 0 : Math.max(...parents.map((p) => resolve(p, seen))) + 1;
    depth.set(id, value);
    return value;
  };
  for (const item of graph.nodes) resolve(item.id);

  const byDepth = new Map<number, string[]>();
  for (const item of graph.nodes) {
    const d = depth.get(item.id) ?? 0;
    byDepth.set(d, [...(byDepth.get(d) ?? []), item.id]);
  }

  const positions = new Map<string, { x: number; y: number }>();
  for (const [d, ids] of byDepth) {
    ids.forEach((id, index) => {
      positions.set(id, { x: d * 200, y: index * 90 + (byDepth.get(d)!.length === 1 ? 90 : 0) });
    });
  }
  return positions;
}
