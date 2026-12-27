// Workflows · Builder, and Workflows · Versions, Triggers & Run History.
// attachments/TRANSCRIPT.md section 09.
//
// The builder is the design's canvas: a palette of step types, a React Flow
// graph with an inspector, undo and redo (zundo), live checks that point at the
// exact step, and Save as a new version. A saved workflow runs on the backend,
// which turns the definition into a LangGraph graph.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { toast } from "sonner";
import { useStore } from "zustand";
import {
  STEP_GAP,
  STEP_WORDS,
  check,
  useWorkflow,
  type Definition,
  type Link,
  type Step,
  type StepType,
} from "../lib/workflowStore";
import { request } from "../lib/api";
import { Icon } from "../components/Icon";
import { PageHeader } from "../components/PageHeader";

type Saved = {
  id: string;
  name: string;
  current_version: number;
  updated_at: string;
  versions?: { version: number; note: string; created_at: string }[];
  definition?: Definition;
};
type WorkflowStepRow = {
  id: number;
  node: string;
  status: string;
  error: string | null;
  state: { label?: string; detail?: string; type?: string } | string;
};

type Run = {
  id: string;
  kind: string;
  status: string;
  result: { results?: Record<string, { status: string; detail?: string }> } | null;
  error: string | null;
  partial: boolean;
  created_at: string;
};

const STEP_ICON: Record<StepType, string> = {
  trigger: "play",
  assistant: "bot",
  condition: "git-branch",
  loop: "repeat",
  variable: "tag",
  sub_workflow: "workflow",
  approval: "shield-check",
  end: "circle-check",
  task: "list-checks",
  note: "sticky-note",
  calendar: "calendar-plus",
  search: "search",
  delay: "clock",
  notify: "bell-ring",
};

const TRIGGER_WORD: Record<string, string> = {
  manual: "When you run it",
  schedule: "On a schedule",
  file_change: "When a file changes",
  new_inbox_item: "On a new inbox item",
  calendar_event: "On a calendar event",
};

// Grouped the way the design's palette is: what talks, what decides, what acts.
const PALETTE: { group: string; types: StepType[] }[] = [
  { group: "Think", types: ["assistant", "search"] },
  { group: "Decide", types: ["condition", "loop", "variable"] },
  { group: "Act", types: ["task", "note", "calendar", "notify"] },
  { group: "Control", types: ["approval", "sub_workflow", "delay", "end"] },
];

function StepNode({ data, selected }: NodeProps) {
  const step = data.step as Step;
  const problem = data.problem as string | undefined;
  // One line of what the step will do, so a node is not just a name.
  const detail =
    step.type === "assistant"
      ? step.prompt
      : step.type === "condition"
        ? step.variable
        : step.type === "variable"
          ? step.name
            ? `{{vars.${step.name}}}`
            : "name this variable"
          : step.type === "trigger"
            ? TRIGGER_WORD[step.kind ?? "manual"]
            : step.type === "task" || step.type === "note"
              ? step.title
              : undefined;
  return (
    <div className={`wf-node wf-${step.type} ${selected ? "wf-selected" : ""} ${problem ? "wf-invalid" : ""}`}>
      {step.type !== "trigger" ? <Handle type="target" position={Position.Left} className="wf-handle" /> : null}
      <span className="wf-node-icon">
        <Icon name={STEP_ICON[step.type] as never} size="md" />
      </span>
      <span className="wf-node-text">
        <span className="wf-node-head">{STEP_WORDS[step.type]}</span>
        <span className="wf-node-label">{step.label || step.id}</span>
        {detail ? <span className="wf-node-detail">{detail}</span> : null}
        {problem ? <span className="wf-node-problem">{problem}</span> : null}
      </span>
      {step.type !== "end" ? <Handle type="source" position={Position.Right} className="wf-handle" /> : null}
    </div>
  );
}

const nodeTypes = { step: StepNode };

/** Give saved steps room for their real width, keeping their row order. */
function spaceOut(definition: Definition): Definition {
  // Only steps without a position are placed. A step the user moved keeps the
  // exact spot it was dropped in.
  let placed = 0;
  return {
    ...definition,
    nodes: definition.nodes.map((node) => {
      if (node.position && typeof node.position.x === "number") return node;
      const position = { x: 40 + placed * STEP_GAP, y: 120 };
      placed += 1;
      return { ...node, position };
    }),
  };
}

/** A readable key from a step's name: "Summarise the week" -> summarise_the_week. */
export function slugify(text: string): string {
  return (
    text
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 40) || "step"
  );
}

/** A key no other step is using. */
function uniqueKey(base: string, taken: Set<string>): string {
  if (!taken.has(base)) return base;
  let index = 2;
  while (taken.has(`${base}_${index}`)) index += 1;
  return `${base}_${index}`;
}

/** The input fields a definition reads: every distinct {{input.name}}. */
function inputFields(definition: Definition): string[] {
  const found = new Set<string>();
  // Every field a step declares, plus anything read as {{input.name}}.
  for (const node of definition.nodes) {
    for (const field of node.inputs ?? []) {
      if (field.name) found.add(field.name);
    }
  }
  const text = JSON.stringify(definition);
  for (const match of text.matchAll(/\{\{\s*input\.([a-zA-Z0-9_]+)\s*\}\}/g)) {
    found.add(match[1]!);
  }
  return [...found].sort();
}

/** The names a step may read: earlier steps and the run's input. */
function availableData(definition: Definition, stepId: string): { token: string; label: string }[] {
  const index = definition.nodes.findIndex((node) => node.id === stepId);
  const earlier = index < 0 ? definition.nodes : definition.nodes.slice(0, index);
  return earlier
    .filter((node) => node.type !== "trigger")
    .map((node) => ({
      token: `{{${node.id}}}`,
      label: `${node.label || node.id} (${STEP_WORDS[node.type].toLowerCase()})`,
    }));
}

function DataHelper({
  options,
  onInsert,
}: {
  options: { token: string; label: string }[];
  onInsert: (token: string) => void;
}) {
  if (options.length === 0) {
    return <p className="data-helper muted">Nothing before this step yet, so there is no data to read.</p>;
  }
  return (
    <div className="data-helper">
      <span className="muted">Insert data from an earlier step:</span>
      <div className="data-tokens">
        {options.map((option) => (
          <button key={option.token} type="button" className="data-token" onClick={() => onInsert(option.token)}>
            {option.label}
          </button>
        ))}
        <button type="button" className="data-token" onClick={() => onInsert("{{input.}}")}>
          the run's input
        </button>
      </div>
    </div>
  );
}

function Builder() {
  const queryClient = useQueryClient();
  const definition = useWorkflow((state) => state.definition);
  const selected = useWorkflow((state) => state.selected);
  const version = useWorkflow((state) => state.version);
  const dirty = useWorkflow((state) => state.dirty);
  const note = useWorkflow((state) => state.note);
  const load = useWorkflow((state) => state.load);
  const addStep = useWorkflow((state) => state.addStep);
  const removeStep = useWorkflow((state) => state.removeStep);
  const moveStep = useWorkflow((state) => state.moveStep);
  const updateStep = useWorkflow((state) => state.updateStep);
  const select = useWorkflow((state) => state.select);
  const connect = useWorkflow((state) => state.connect);
  const disconnect = useWorkflow((state) => state.disconnect);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const setName = useWorkflow((state) => state.setName);
  const setNote = useWorkflow((state) => state.setNote);
  const markSaved = useWorkflow((state) => state.markSaved);
  const addInput = useWorkflow((state) => state.addInput);
  const updateInput = useWorkflow((state) => state.updateInput);
  const removeInput = useWorkflow((state) => state.removeInput);

  // Undo and redo come from zundo's history stack.
  const undo = useStore(useWorkflow.temporal, (state) => state.undo);
  const redo = useStore(useWorkflow.temporal, (state) => state.redo);
  const canUndo = useStore(useWorkflow.temporal, (state) => state.pastStates.length > 0);
  const canRedo = useStore(useWorkflow.temporal, (state) => state.futureStates.length > 0);

  const saved = useQuery({
    queryKey: ["workflow-definitions"],
    queryFn: () => request<{ items: Saved[]; count: number }>("/workflows/definitions"),
  });
  const runs = useQuery({
    queryKey: ["workflow-runs"],
    queryFn: () => request<{ items: Run[]; count: number }>("/workflows/runs?limit=20"),
  });
  const [activeId, setActiveId] = useState<string | null>(null);
  const [panel, setPanel] = useState<"steps" | "versions" | "runs">("steps");
  const [liveRun, setLiveRun] = useState<string | null>(null);
  const [runInput, setRunInput] = useState<Record<string, string> | null>(null);

  // While a run is live, poll it so each step appears as it finishes. A finished
  // run stops the polling and refreshes the history.
  const live = useQuery({
    queryKey: ["workflow-run", liveRun],
    queryFn: () =>
      request<{ run: { status: string; error: string | null }; steps: WorkflowStepRow[] }>(
        `/workflows/runs/${liveRun}`,
      ),
    enabled: Boolean(liveRun),
    refetchInterval: (query) => {
      const status = query.state.data?.run.status;
      return status && ["succeeded", "failed", "cancelled"].includes(status) ? false : 900;
    },
  });

  useEffect(() => {
    const status = live.data?.run.status;
    if (status && ["succeeded", "failed", "cancelled"].includes(status)) {
      void queryClient.invalidateQueries({ queryKey: ["workflow-runs"] });
    }
  }, [live.data?.run.status, queryClient]);

  // Open the first saved workflow, or start from the built-in template.
  useEffect(() => {
    if (activeId || !saved.data) return;
    const first = saved.data.items[0];
    if (first) void open(first.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved.data]);

  const open = async (id: string) => {
    try {
      const full = await request<Saved>(`/workflows/definitions/${id}`);
      if (full.definition) {
        load(spaceOut(full.definition), full.current_version);
        setActiveId(id);
      }
    } catch {
      toast.error("That workflow could not be opened.");
    }
  };

  const problems = useMemo(() => check(definition), [definition]);
  const problemByNode = useMemo(() => {
    const map = new Map<string, string>();
    for (const problem of problems) if (problem.node && !map.has(problem.node)) map.set(problem.node, problem.message);
    return map;
  }, [problems]);

  const nodes: Node[] = definition.nodes.map((step) => ({
    id: step.id,
    type: "step",
    position: step.position ?? { x: 0, y: 0 },
    data: { step, problem: problemByNode.get(step.id) },
    selected: step.id === selected,
  }));

  const edges: Edge[] = definition.edges.map((link, index) => ({
    id: `e-${index}`,
    source: link.source,
    target: link.target,
    selected: `e-${index}` === selectedEdge,
    label: link.branch === "normal" ? undefined : link.branch,
    className: `wf-edge wf-edge-${link.branch}`,
    animated: false,
  }));

  const onConnect = useCallback(
    (connection: Connection) => {
      if (!connection.source || !connection.target) return;
      connect(connection.source, connection.target);
    },
    [connect],
  );

  const save = async () => {
    try {
      if (!activeId) {
        const created = await request<Saved>("/workflows/definitions", {
          method: "POST",
          body: { definition, note: note || "First version" },
        });
        setActiveId(created.id);
        markSaved(created.current_version);
        toast("Workflow saved");
      } else {
        const updated = await request<Saved>(`/workflows/definitions/${activeId}`, {
          method: "PUT",
          body: { definition, note: note || `Version ${version + 1}` },
        });
        markSaved(updated.current_version);
        toast(`Saved as version ${updated.current_version}`);
      }
      void queryClient.invalidateQueries({ queryKey: ["workflow-definitions"] });
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "The workflow could not be saved.");
    }
  };

  const startRun = async () => {
    if (!activeId) return;
    const fields = inputFields(definition);
    // Nothing to ask for: start at once. Otherwise ask for each value.
    if (fields.length > 0 && !runInput) {
      setRunInput(Object.fromEntries(fields.map((field) => [field, ""])));
      return;
    }
    try {
      const started = await request<{ run_id: string }>(`/workflows/definitions/${activeId}/runs`, {
        method: "POST",
        body: { input: runInput ?? {} },
      });
      setRunInput(null);
      setLiveRun(started.run_id);
      setPanel("runs");
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "The run could not start.");
    }
  };

  const newWorkflow = () => {
    load(
      {
        name: "New workflow",
        nodes: [
          { id: "trigger", type: "trigger", kind: "manual", label: "Trigger", position: { x: 40, y: 120 } },
          { id: "end", type: "end", label: "End", position: { x: 40 + STEP_GAP, y: 120 } },
        ],
        edges: [{ source: "trigger", target: "end", branch: "normal" }],
      },
      0,
    );
    setActiveId(null);
    setName("New workflow");
  };

  const deleteWorkflow = async (id: string, name: string) => {
    if (!window.confirm(`Delete “${name}” and all its versions? This cannot be undone.`)) return;
    try {
      await request(`/workflows/definitions/${id}`, { method: "DELETE" });
      toast("Workflow deleted");
      void queryClient.invalidateQueries({ queryKey: ["workflow-definitions"] });
      if (activeId === id) newWorkflow();
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "Could not delete.");
    }
  };

  const restore = async (versionToRestore: number) => {
    if (!activeId) return;
    try {
      const restored = await request<Saved>(`/workflows/definitions/${activeId}/restore`, {
        method: "POST",
        body: { version: versionToRestore },
      });
      markSaved(restored.current_version);
      if (restored.definition) load(restored.definition, restored.current_version);
      toast(`Restored v${versionToRestore} as v${restored.current_version}`);
    } catch (error) {
      toast.error((error as { message?: string }).message ?? "That version could not be restored.");
    }
  };

  const step = definition.nodes.find((node) => node.id === selected) ?? null;

  return (
    <section className="workflows">
      <PageHeader
        title={definition.name}
        subtitle={`Workflow · version ${version || "unsaved"}${dirty ? " · unsaved changes" : ""}`}
        actions={
          <>
            <button type="button" className="btn" onClick={() => undo()} disabled={!canUndo} aria-label="Undo">
              <Icon name="undo-2" size="sm" />
            </button>
            <button type="button" className="btn" onClick={() => redo()} disabled={!canRedo} aria-label="Redo">
              <Icon name="redo-2" size="sm" />
            </button>
            <button type="button" className="btn" onClick={() => void save()} disabled={!dirty && activeId !== null}>
              <Icon name="check" size="sm" /> Save version
            </button>
            <button type="button" className="btn btn-primary" onClick={() => void startRun()} disabled={!activeId || problems.length > 0}>
              <Icon name="play" size="sm" /> Run
            </button>
          </>
        }
      />

      <div className="builder-layout">
        <aside className="builder-list">
          <button type="button" className="btn btn-primary new-workflow" onClick={newWorkflow}>
            <Icon name="plus" size="sm" /> New workflow
          </button>
          <h3 className="builder-list-title">Workflows</h3>
          <ul className="workflow-list">
            {(saved.data?.items ?? []).map((item) => (
              <li key={item.id}>
                <div className={item.id === activeId ? "workflow-row active" : "workflow-row"}>
                  <button type="button" className="workflow-item" onClick={() => void open(item.id)}>
                    <strong>{item.name}</strong>
                    <span className="muted">v{item.current_version} · {new Date(item.updated_at).toLocaleDateString()}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost workflow-delete"
                    aria-label={`Delete ${item.name}`}
                    onClick={() => void deleteWorkflow(item.id, item.name)}
                  >
                    <Icon name="trash-2" size="sm" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </aside>

        <div className="builder-canvas">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodeClick={(_, node) => {
              select(node.id);
              setSelectedEdge(null);
            }}
            onNodeDrag={(_, node) => moveStep(node.id, node.position)}
            onNodeDragStop={(_, node) => moveStep(node.id, node.position)}
            onConnect={onConnect}
            onNodesDelete={(deleted) => deleted.forEach((node) => removeStep(node.id))}
            onEdgesDelete={(deleted) => {
              // React Flow reports the links it deleted; the store drops them.
              deleted.forEach((edge) => disconnect(edge.source, edge.target));
              setSelectedEdge(null);
            }}
            onEdgeClick={(event, edge) => {
              event.stopPropagation();
              setSelectedEdge(edge.id);
              select(null);
            }}
            onPaneClick={() => {
              select(null);
              setSelectedEdge(null);
            }}
            onInit={(instance) => {
              // Re-fit once nodes have measured, so the last node is not clipped.
              window.setTimeout(() => instance.fitView({ padding: 0.12, maxZoom: 1 }), 120);
            }}
            elementsSelectable
            edgesFocusable
            edgesReconnectable
            fitView
            nodesConnectable
            deleteKeyCode={["Backspace", "Delete"]}
          >
            <Background />
            <Controls showInteractive={false} />
          </ReactFlow>
        {step ? (
          <aside className="step-panel" aria-label={`${STEP_WORDS[step.type]} settings`}>
            <div className="step-panel-head">
              <span className="step-panel-title">
              <Icon name={STEP_ICON[step.type] as never} size="sm" /> {STEP_WORDS[step.type]}
              </span>
              <button type="button" className="btn btn-ghost" onClick={() => select(null)} aria-label="Close">
              <Icon name="x" size="sm" />
              </button>
            </div>

            <section className="step-input-pane" aria-label="Available data">
              <h4>Available to this step</h4>
              {availableData(definition, step.id).length === 0 ? (
                <p className="muted">Nothing earlier in the flow yet.</p>
              ) : (
                <ul>
                  {availableData(definition, step.id).map((option) => (
                    <li key={option.token}>
                      <code>{option.token}</code>
                      <span className="muted">{option.label}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <fieldset className="step-fieldset">
              <legend>Basics</legend>
              <label htmlFor="wf-label">Name</label>
              <input
                id="wf-label"
                value={step.label ?? ""}
                placeholder={STEP_WORDS[step.type]}
                onChange={(event) => updateStep(step.id, { label: event.target.value })}
              />
              <label htmlFor="wf-key">Reference name</label>
              <input
                id="wf-key"
                value={step.key ?? ""}
                placeholder="summarise_the_week"
                aria-describedby="wf-key-help"
                onChange={(event) => {
                  const next = slugify(event.target.value);
                  if (next !== (step.key ?? "")) updateStep(step.id, { key: next });
                }}
              />
              <p id="wf-key-help" className="hint">
                Other steps use <code>{`{{${step.key || "reference_name"}}}`}</code> to read this one.
                Lowercase letters, numbers and underscores.
              </p>
            </fieldset>

            <fieldset className="step-fieldset">
              <legend>What it does</legend>
              {step.type === "trigger" ? (
                <>
                  <label htmlFor="wf-kind">Starts</label>
                  <select
                    id="wf-kind"
                    value={step.kind ?? "manual"}
                    onChange={(event) => updateStep(step.id, { kind: event.target.value })}
                  >
                    <option value="manual">When you run it</option>
                    <option value="schedule">On a schedule</option>
                    <option value="file_change">When a file changes</option>
                    <option value="new_inbox_item">On a new inbox item</option>
                    <option value="calendar_event">On a calendar event</option>
                  </select>
                </>
            ) : null}
              {step.type === "assistant" ? (
                <>
                  <label htmlFor="wf-prompt">Prompt</label>
                  <textarea
                    id="wf-prompt"
                    rows={3}
                    value={step.prompt ?? ""}
                    placeholder="Use a value below, or type {{step_id}}"
                    onChange={(event) => updateStep(step.id, { prompt: event.target.value })}
                  />
                  <DataHelper
                    options={availableData(definition, step.id)}
                    onInsert={(token) => updateStep(step.id, { prompt: `${step.prompt ?? ""}${token}` })}
                  />
                  <details className="step-optional">
                    <summary>Optional settings</summary>
                    <label htmlFor="wf-instruction">Instruction for the model</label>
                    <input
                      id="wf-instruction"
                      value={step.instruction ?? ""}
                      placeholder="You are a careful assistant."
                      onChange={(event) => updateStep(step.id, { instruction: event.target.value })}
                    />
                  </details>
                </>
            ) : null}
              {step.type === "condition" ? (
                <>
                  <label htmlFor="wf-var">Variable</label>
                  <input
                    id="wf-var"
                    value={step.variable ?? ""}
                    onChange={(event) => updateStep(step.id, { variable: event.target.value })}
                  />
                  <label htmlFor="wf-op">Test</label>
                  <select
                    id="wf-op"
                    value={step.operator ?? "not_empty"}
                    onChange={(event) => updateStep(step.id, { operator: event.target.value })}
                  >
                    <option value="not_empty">is not empty</option>
                    <option value="is_empty">is empty</option>
                    <option value="equals">equals</option>
                    <option value="not_equals">does not equal</option>
                    <option value="contains">contains</option>
                  </select>
                  <label htmlFor="wf-val">Value</label>
                  <input
                    id="wf-val"
                    value={step.value ?? ""}
                    onChange={(event) => updateStep(step.id, { value: event.target.value })}
                  />
                </>
            ) : null}
              {step.type === "loop" ? (
                <>
                  <label htmlFor="wf-over">List to walk</label>
                  <input
                    id="wf-over"
                    value={step.over ?? ""}
                    onChange={(event) => updateStep(step.id, { over: event.target.value })}
                  />
                </>
            ) : null}
              {step.type === "variable" ? (
                <>
                  <p className="hint">
                    A variable is a named value. Later steps read it as{" "}
                    <code>{`{{vars.${step.name || "name"}}}`}</code>.
                  </p>
                  <label htmlFor="wf-name">Variable name</label>
                  <input
                    id="wf-name"
                    value={step.name ?? ""}
                    placeholder="summary"
                    aria-describedby="wf-name-help"
                    onChange={(event) => updateStep(step.id, { name: event.target.value.replace(/[^a-zA-Z0-9_]/g, "_") })}
                  />
                  <p id="wf-name-help" className="hint">
                    Letters, numbers and underscores. This name is how every later step refers to it.
                  </p>
                  <label htmlFor="wf-expr">Value (text, or a reference)</label>
                  <input
                    id="wf-expr"
                    value={step.expression ?? ""}
                    placeholder="A fixed value, or pick one below"
                    onChange={(event) => updateStep(step.id, { expression: event.target.value })}
                  />
                  <DataHelper
                    options={availableData(definition, step.id)}
                    onInsert={(token) => updateStep(step.id, { expression: `${step.expression ?? ""}${token}` })}
                  />
                </>
            ) : null}
              {step.type === "task" ? (
                <>
                  <label htmlFor="wf-title">Task title</label>
                  <input id="wf-title" value={step.title ?? ""} onChange={(event) => updateStep(step.id, { title: event.target.value })} />
                  <DataHelper
                    options={availableData(definition, step.id)}
                    onInsert={(token) => updateStep(step.id, { title: `${step.title ?? ""}${token}` })}
                  />
                  <label htmlFor="wf-details">Details</label>
                  <textarea id="wf-details" rows={2} value={step.details ?? ""} onChange={(event) => updateStep(step.id, { details: event.target.value })} />
                </>
            ) : null}
              {step.type === "note" ? (
                <>
                  <label htmlFor="wf-ntitle">Note title</label>
                  <input id="wf-ntitle" value={step.title ?? ""} onChange={(event) => updateStep(step.id, { title: event.target.value })} />
                  <DataHelper
                    options={availableData(definition, step.id)}
                    onInsert={(token) => updateStep(step.id, { title: `${step.title ?? ""}${token}` })}
                  />
                  <label htmlFor="wf-nbody">Body</label>
                  <textarea id="wf-nbody" rows={3} value={step.body ?? ""} onChange={(event) => updateStep(step.id, { body: event.target.value })} />
                </>
            ) : null}
              {step.type === "calendar" ? (
                <>
                  <label htmlFor="wf-ctitle">Event title</label>
                  <input id="wf-ctitle" value={step.title ?? ""} onChange={(event) => updateStep(step.id, { title: event.target.value })} />
                  <label htmlFor="wf-cmin">Length (minutes)</label>
                  <input id="wf-cmin" type="number" min={5} step={5} value={step.minutes ?? 60} onChange={(event) => updateStep(step.id, { minutes: Number(event.target.value) })} />
                </>
            ) : null}
              {step.type === "search" ? (
                <>
                  <label htmlFor="wf-query">Search for</label>
                  <input id="wf-query" value={step.query ?? ""} onChange={(event) => updateStep(step.id, { query: event.target.value })} />
                  <DataHelper
                    options={availableData(definition, step.id)}
                    onInsert={(token) => updateStep(step.id, { query: `${step.query ?? ""}${token}` })}
                  />
                  <label htmlFor="wf-svar">Store results in</label>
                  <input id="wf-svar" value={step.variable ?? ""} onChange={(event) => updateStep(step.id, { variable: event.target.value })} />
                </>
            ) : null}
              {step.type === "delay" ? (
                <>
                  <label htmlFor="wf-secs">Wait (seconds)</label>
                  <input id="wf-secs" type="number" min={0} value={step.seconds ?? 0} onChange={(event) => updateStep(step.id, { seconds: Number(event.target.value) })} />
                </>
            ) : null}
              {step.type === "notify" ? (
                <>
                  <label htmlFor="wf-msg">Message</label>
                  <input id="wf-msg" value={step.message ?? ""} onChange={(event) => updateStep(step.id, { message: event.target.value })} />
                </>
            ) : null}
              {step.type === "sub_workflow" ? (
                <>
                  <label htmlFor="wf-sub">Workflow</label>
                  <input
                    id="wf-sub"
                    value={step.workflow ?? ""}
                    onChange={(event) => updateStep(step.id, { workflow: event.target.value })}
                  />
                </>
            ) : null}
            </fieldset>

            <fieldset className="step-fieldset">
              <legend>Fields this step needs</legend>
              <p className="hint">
                Each field belongs to this step. Read one later as{" "}
                <code>{`{{${step.key || step.id}.${"field"}}}`}</code>.
              </p>
              {(step.inputs ?? []).map((field, index) => (
                <div key={index} className="input-row">
                  <input
                    aria-label={`Field ${index + 1} name`}
                    value={field.name ?? ""}
                    placeholder="topic"
                    onChange={(event) =>
                      updateStep(step.id, {
                        inputs: (step.inputs ?? []).map((item, at) =>
                          at === index ? { ...item, name: slugify(event.target.value) } : item,
                        ),
                      })
                    }
                  />
                  <select
                    aria-label={`Field ${index + 1} type`}
                    value={field.type ?? "text"}
                    onChange={(event) =>
                      updateStep(step.id, {
                        inputs: (step.inputs ?? []).map((item, at) =>
                          at === index ? { ...item, type: event.target.value } : item,
                        ),
                      })
                    }
                  >
                    <option value="text">text</option>
                    <option value="number">number</option>
                    <option value="boolean">true/false</option>
                  </select>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    aria-label={`Remove field ${index + 1}`}
                    onClick={() =>
                      updateStep(step.id, {
                        inputs: (step.inputs ?? []).filter((_, at) => at !== index),
                      })
                    }
                  >
                    <Icon name="x" size="sm" />
                  </button>
                </div>
              ))}
              <button
                type="button"
                className="btn"
                onClick={() =>
                  updateStep(step.id, {
                    inputs: [...(step.inputs ?? []), { name: "", type: "text" }],
                  })
                }
              >
                <Icon name="plus" size="sm" /> Add a field
              </button>
            </fieldset>

            <fieldset className="step-fieldset">
              <legend>Passes on</legend>
              <label htmlFor="wf-output">What later steps receive</label>
              <select
                id="wf-output"
                value={step.output ?? "answer"}
                onChange={(event) => updateStep(step.id, { output: event.target.value as Step["output"] })}
              >
                <option value="answer">Its whole answer</option>
                <option value="first_line">The first line only</option>
                <option value="first_paragraph">The first paragraph</option>
                <option value="nothing">Nothing (a side effect only)</option>
              </select>
              <p className="hint">
                Later steps read this as <code>{`{{${step.id}}}`}</code>.
              </p>
            </fieldset>

            <div className="step-panel-actions">
              <button type="button" className="btn btn-danger" onClick={() => removeStep(step.id)}>
              <Icon name="trash-2" size="sm" /> Remove step
              </button>
              <button type="button" className="btn" onClick={() => select(null)}>
              Done
              </button>
            </div>
          </aside>
        ) : null}

            <div className="builder-tabs" role="tablist" aria-label="Workflow panels">
              {(["steps", "versions", "runs"] as const).map((value) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={panel === value}
                className={panel === value ? "builder-tab active" : "builder-tab"}
                onClick={() => setPanel(value)}
              >
                {value === "steps" ? "Steps" : value === "versions" ? "Versions" : "Runs"}
              </button>
              ))}
            </div>

            {panel === "steps" ? (
              <section className="builder-card">
              <h3>Steps</h3>
              <ul className="step-buttons">
                {definition.nodes.map((node) => (
                  <li key={node.id}>
                    <button
                      type="button"
                      className={node.id === selected ? "btn btn-primary" : "btn"}
                      aria-pressed={node.id === selected}
                      onClick={() => select(node.id)}
                    >
                      {STEP_WORDS[node.type]}: {node.label || node.id}
                    </button>
                  </li>
                ))}
              </ul>
              </section>
            ) : null}

            {panel === "steps" ? (
              <section className="links-table builder-card">
              <h3>Links</h3>
              <table className="table">
                <thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Kind</th></tr></thead>
                <tbody>
                  {definition.edges.map((link, index) => (
                    <tr key={index}>
                      <th scope="row">{definition.nodes.find((n) => n.id === link.source)?.label ?? link.source}</th>
                      <td>{definition.nodes.find((n) => n.id === link.target)?.label ?? link.target}</td>
                      <td>{link.branch}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </section>
            ) : null}

            {panel === "versions" ? (
              <section className="builder-card">
              <h3>Versions</h3>
              {(saved.data?.items.find((item) => item.id === activeId)?.versions ?? []).length > 0 ? (
                <ul className="version-list">
                  {saved.data?.items.find((item) => item.id === activeId)?.versions?.map((v) => (
                    <li key={v.version}>
                      <button type="button" className="version" onClick={() => void restore(v.version)}>
                        <strong>v{v.version}</strong> {v.note || ""}
                        <span className="muted">{new Date(v.created_at).toLocaleString()}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted">No saved versions yet.</p>
              )}
              </section>
            ) : null}

            {runInput ? (
            <section className="builder-card" aria-label="Run input">
              <h3>Run input</h3>
              <p className="muted">This workflow reads these values. They are available to every step as {"{{input.name}}"}.</p>
              {Object.keys(runInput).map((field) => (
                <div key={field}>
                  <label htmlFor={`run-${field}`}>{field}</label>
                  <input
                    id={`run-${field}`}
                    value={runInput[field] ?? ""}
                    onChange={(event) => setRunInput({ ...runInput, [field]: event.target.value })}
                  />
                </div>
              ))}
              <div className="editor-actions">
                <button type="button" className="btn" onClick={() => setRunInput(null)}>
                  Cancel
                </button>
                <button type="button" className="btn btn-primary" onClick={() => void startRun()}>
                  <Icon name="play" size="sm" /> Start run
                </button>
              </div>
            </section>
          ) : null}

          {panel === "runs" && liveRun ? (
              <section className="builder-card builder-live" aria-live="polite">
              <h3>
                {live.data?.run.status === "succeeded"
                  ? "Finished"
                  : live.data?.run.status === "failed"
                    ? "Failed"
                    : "Running…"}
                {/* How far along the run is, in steps rather than a spinner. */}
                <span className="live-count">
                  {(live.data?.steps ?? []).length} of {definition.nodes.length} steps
                </span>
              </h3>
              <div
                className="live-bar"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={definition.nodes.length}
                aria-valuenow={(live.data?.steps ?? []).length}
                aria-label="Steps finished"
              >
                <span
                  style={{
                    width: `${Math.min(
                      100,
                      ((live.data?.steps ?? []).length / Math.max(definition.nodes.length, 1)) * 100,
                    )}%`,
                  }}
                />
              </div>
              <ol className="steps">
                {(live.data?.steps ?? []).map((step) => {
                  const state = typeof step.state === "string" ? null : step.state;
                  return (
                    <li key={step.id} className={`step step-${step.status}`}>
                      <span className="step-icon" aria-hidden="true">
                        {step.status === "failed" ? "✗" : "✓"}
                      </span>
                      <span className="step-name">{state?.label ?? step.node}</span>
                      {state?.detail ? <p className="step-detail">{state.detail}</p> : null}
                      {step.error ? <p className="field-error">{step.error}</p> : null}
                    </li>
                  );
                })}
              </ol>
              {live.data && (live.data.steps ?? []).length === 0 ? (
                <p className="muted">Starting…</p>
            ) : null}
              {live.data?.run.error ? <p className="field-error">{live.data.run.error}</p> : null}
              <div className="editor-actions">
                <button type="button" className="btn" onClick={() => setLiveRun(null)}>
                  Hide
                </button>
              </div>
              </section>
            ) : null}

            {panel === "runs" ? (
              <section className="builder-card">
              <h3>Run history</h3>
              {(runs.data?.items ?? []).length > 0 ? (
                <ul className="run-list">
                  {runs.data!.items.map((run) => (
                    <li key={run.id}>
                      <button type="button" className="link" onClick={() => setLiveRun(run.id)}>
                        show steps
                      </button>
                      <span className={`badge ${run.status === "failed" ? "badge-p1" : run.status === "succeeded" ? "badge-ok" : "badge-p3"}`}>
                        <span aria-hidden="true">●</span> {run.partial ? "Undone" : run.status}
                      </span>
                      <span className="muted">{new Date(run.created_at).toLocaleString()}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted">No runs yet.</p>
              )}
              </section>
            ) : null}
        </div>

        <aside className="builder-side">
          <section className="builder-card">
            <h3>Add a step</h3>
            {PALETTE.map((section) => (
              <div key={section.group} className="palette-group">
                <span className="palette-group-name">{section.group}</span>
                <div className="palette">
                  {section.types.map((type) => (
                    <button key={type} type="button" className="palette-item" onClick={() => addStep(type)}>
                      <Icon name={STEP_ICON[type] as never} size="sm" /> {STEP_WORDS[type]}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </section>

          {selectedEdge ? (
            <section className="builder-card">
              <h3>Link</h3>
              <p className="muted">
                {(() => {
                  const index = Number(selectedEdge.replace("e-", ""));
                  const link = definition.edges[index];
                  if (!link) return "This link is gone.";
                  const from = definition.nodes.find((node) => node.id === link.source)?.label ?? link.source;
                  const to = definition.nodes.find((node) => node.id === link.target)?.label ?? link.target;
                  return `${from} → ${to} (${link.branch})`;
                })()}
              </p>
              <div className="editor-actions">
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={() => {
                    const index = Number(selectedEdge.replace("e-", ""));
                    const link = definition.edges[index];
                    if (link) disconnect(link.source, link.target);
                    setSelectedEdge(null);
                  }}
                >
                  <Icon name="trash-2" size="sm" /> Delete link
                </button>
              </div>
            </section>
          ) : null}

          {problems.length > 0 ? (
            <section className="builder-card builder-problems" role="alert">
              <h3>
                {problems.length} problem{problems.length === 1 ? "" : "s"}
              </h3>
              <ul>
                {problems.map((problem, index) => (
                  <li key={index}>
                    <button
                      type="button"
                      className="link"
                      onClick={() => select(problem.node)}
                      disabled={!problem.node}
                    >
                      {problem.message}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <p className="builder-ok"><Icon name="circle-check" size="sm" /> No problems.</p>
          )}
        </aside>
      </div>
    </section>
  );
}

export function WorkflowsScreen() {
  return (
    <ReactFlowProvider>
      <Builder />
    </ReactFlowProvider>
  );
}
