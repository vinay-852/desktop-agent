// Workflows · Builder, and Versions, Triggers & Run History.
// attachments/TRANSCRIPT.md section 09.
//
// The accessibility contract is explicit: "Steps are buttons; links are listed in
// a table." So the canvas is never the only way to read or operate a workflow —
// every node is focusable and the same graph is rendered as a table beside it.
import { useMemo, useState } from "react";
import { ReactFlow, Background, Controls, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { graphFor, layout, validate, WORKFLOW_GRAPHS } from "../lib/graphs";
import type { WorkflowRun } from "../lib/types";

const KIND_WORD: Record<string, string> = {
  trigger: "Trigger",
  assistant: "Assistant",
  condition: "Condition",
  loop: "Loop",
  subworkflow: "Sub-workflow",
  end: "End",
};

export function WorkflowsScreen() {
  const [kind, setKind] = useState(WORKFLOW_GRAPHS[0]!.kind);
  const [selected, setSelected] = useState<string | null>(null);

  const graph = graphFor(kind)!;
  const issues = validate(graph);
  const positions = useMemo(() => layout(graph), [graph]);

  const nodes: Node[] = graph.nodes.map((item) => {
    const position = positions.get(item.id) ?? { x: 0, y: 0 };
    return {
      id: item.id,
      position,
      data: { label: `${KIND_WORD[item.kind]} · ${item.label}` },
      // Each step is a real button in the DOM, so it is reachable by Tab.
      type: "default",
      className: [
        "wf-node",
        `wf-${item.kind}`,
        selected === item.id ? "wf-selected" : "",
        issues.some((issue) => issue.nodeId === item.id) ? "wf-invalid" : "",
      ].join(" "),
      ariaLabel: `${KIND_WORD[item.kind]}: ${item.label}`,
      focusable: true,
    };
  });

  const edges: Edge[] = graph.edges.map((edge, index) => ({
    id: `e${index}`,
    source: edge.from,
    target: edge.to,
    className: `wf-edge wf-edge-${edge.kind}`,
    animated: false,
  }));

  const runs = useQuery({
    queryKey: ["workflow-runs", kind],
    queryFn: () => request<{ items: WorkflowRun[]; count: number }>("/workflows/runs?limit=20"),
  });

  const history = (runs.data?.items ?? []).filter((run) => run.kind === kind);

  return (
    <section className="workflows">
      <header className="page-head">
        <div>
          <h2>{graph.title}</h2>
          <p className="muted">
            {graph.nodes.length} steps · {graph.edges.length} links
          </p>
        </div>
        <label className="field-inline">
          Workflow
          <select value={kind} onChange={(event) => setKind(event.target.value)}>
            {WORKFLOW_GRAPHS.map((item) => (
              <option key={item.kind} value={item.kind}>
                {item.title}
              </option>
            ))}
          </select>
        </label>
      </header>

      <div className="canvas-wrap">
        {/* The canvas is the visual view. The step buttons beside it and the links
            table below are the keyboard and screen-reader path, which is what the
            design's accessibility page requires. */}
        <div className="canvas" role="group" aria-label={`${graph.title} canvas, visual view`}>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            fitView
            nodesDraggable={false}
            nodesConnectable={false}
            elementsSelectable
            onNodeClick={(_, node) => setSelected(node.id)}
          >
            <Background />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>

        <aside className="canvas-side">
          <h3>Steps</h3>
          <ul className="step-buttons">
            {graph.nodes.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={selected === item.id ? "btn btn-primary" : "btn"}
                  aria-pressed={selected === item.id}
                  onClick={() => setSelected(item.id)}
                >
                  {KIND_WORD[item.kind]}: {item.label}
                </button>
              </li>
            ))}
          </ul>

          {issues.length > 0 ? (
            <div className="panel-bad" role="alert">
              <p>
                <strong>
                  {issues.length} problem{issues.length === 1 ? "" : "s"}
                </strong>
              </p>
              <ul>
                {issues.map((issue) => (
                  <li key={issue.nodeId}>
                    <button type="button" className="link" onClick={() => setSelected(issue.nodeId)}>
                      {issue.message}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </aside>
      </div>

      <section className="links-table">
        <h3>Links</h3>
        <p className="hint">
          The same graph as a table, so it can be read and checked without the canvas.
        </p>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">From</th>
              <th scope="col">To</th>
              <th scope="col">Kind</th>
            </tr>
          </thead>
          <tbody>
            {graph.edges.map((edge, index) => (
              <tr key={index}>
                <th scope="row">{graph.nodes.find((n) => n.id === edge.from)?.label}</th>
                <td>{graph.nodes.find((n) => n.id === edge.to)?.label}</td>
                <td>
                  <span className="badge badge-p3">
                    <span aria-hidden="true">●</span> {edge.kind}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="run-history">
        <h3>Run history</h3>
        {history.length === 0 ? (
          <p className="muted">No runs of this workflow yet.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Status</th>
                <th scope="col">Started</th>
              </tr>
            </thead>
            <tbody>
              {history.map((run) => (
                <tr key={run.id}>
                  <th scope="row">{run.id}</th>
                  <td>
                    <span className={`badge ${run.status === "failed" || run.partial ? "badge-p1" : "badge-ok"}`}>
                      <span aria-hidden="true">●</span> {run.partial ? "Undone" : run.status}
                    </span>
                  </td>
                  <td className="muted">{new Date(run.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}
