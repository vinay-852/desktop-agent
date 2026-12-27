// The workflow builder's state: steps, links, undo/redo and the checks.
//
// Zustand holds the graph so the canvas, the palette, the inspector and the
// problems panel all read the same thing. `zundo` keeps the undo stack, so Undo
// and Redo are real history, not a single "revert" button.
import { create } from "zustand";
import { temporal } from "zundo";

export type StepType =
  | "trigger"
  | "assistant"
  | "condition"
  | "loop"
  | "variable"
  | "sub_workflow"
  | "approval"
  | "end"
  | "task"
  | "note"
  | "calendar"
  | "search"
  | "delay"
  | "notify";

export type Step = {
  id: string;
  type: StepType;
  label?: string;
  position?: { x: number; y: number };
  kind?: string;
  config?: Record<string, unknown>;
  assistant?: string;
  prompt?: string;
  instruction?: string;
  variable?: string;
  operator?: string;
  value?: string;
  over?: string;
  title?: string;
  details?: string;
  priority?: number;
  body?: string;
  starts_at?: string;
  minutes?: number;
  query?: string;
  seconds?: number;
  output?: "answer" | "first_line" | "first_paragraph" | "nothing";
  /** The readable name other steps use to reference this one. */
  key?: string;
  /** True once the author typed a key, so a rename does not overwrite it. */
  keyLocked?: boolean;
  /** Fields this step needs, owned by the step rather than the workflow. */
  inputs?: { name?: string; type?: string }[];
  name?: string;
  expression?: string;
  workflow?: string;
  message?: string;
  reason?: string;
};

export type Link = { source: string; target: string; branch: "normal" | "yes" | "no" | "loop" };

export type Input = { name?: string; type?: string; default?: unknown; required?: boolean };

export type Definition = {
  name: string;
  description?: string;
  nodes: Step[];
  edges: Link[];
  variables?: Input[];
};

export type Problem = { node: string | null; message: string };

/** Horizontal spacing between steps, wide enough for the node plus its gap. */
export const STEP_GAP = 280;

export const STEP_WORDS: Record<StepType, string> = {
  trigger: "Trigger",
  assistant: "Assistant",
  condition: "Condition",
  loop: "Loop",
  variable: "Variable",
  sub_workflow: "Sub-workflow",
  approval: "Approval",
  end: "End",
  task: "Create a task",
  note: "Write a note",
  calendar: "Add an event",
  search: "Search knowledge",
  delay: "Wait",
  notify: "Notify",
};

/** The rules the builder checks while you draw, the same ones the backend runs. */
export function check(definition: Definition): Problem[] {
  const problems: Problem[] = [];
  const nodes = definition.nodes;
  const edges = definition.edges;
  const outgoing = new Map<string, Link[]>();
  const incoming = new Map<string, Link[]>();
  for (const link of edges) {
    outgoing.set(link.source, [...(outgoing.get(link.source) ?? []), link]);
    incoming.set(link.target, [...(incoming.get(link.target) ?? []), link]);
  }

  const triggers = nodes.filter((node) => node.type === "trigger");
  const ends = nodes.filter((node) => node.type === "end");
  if (triggers.length === 0) problems.push({ node: null, message: "Add a Trigger step to start the workflow." });
  if (triggers.length > 1) problems.push({ node: triggers[1]!.id, message: "A workflow has only one trigger." });
  if (ends.length === 0) problems.push({ node: null, message: "Add an End step so the workflow can finish." });

  for (const node of nodes) {
    const out = outgoing.get(node.id) ?? [];
    const into = incoming.get(node.id) ?? [];
    if (node.type === "end" && out.length > 0) problems.push({ node: node.id, message: "Nothing can come after End." });
    if (node.type === "trigger" && into.length > 0) problems.push({ node: node.id, message: "Nothing can come before the trigger." });
    if (node.type === "condition") {
      const branches = new Set(out.map((link) => link.branch));
      if (!branches.has("yes") || !branches.has("no")) {
        problems.push({ node: node.id, message: "A condition needs both a yes and a no link." });
      }
      if (!node.variable) problems.push({ node: node.id, message: "Pick a variable to test." });
      if (!node.operator) problems.push({ node: node.id, message: "Pick how to test the variable." });
    }
    if (node.type === "loop") {
      if (!node.over) problems.push({ node: node.id, message: "A loop needs a list to walk." });
      if (!out.some((link) => link.branch === "loop")) {
        problems.push({ node: node.id, message: "A loop needs a link back for each item." });
      }
    }
    if (node.type === "assistant" && !node.prompt) {
      problems.push({ node: node.id, message: "An assistant step needs a prompt." });
    }
    if (node.key !== undefined && node.key !== "" && !/^[a-z0-9_]+$/.test(node.key)) {
      problems.push({ node: node.id, message: "The reference name uses lowercase letters, numbers and underscores." });
    }
    if (node.type === "variable" && !node.name) {
      problems.push({ node: node.id, message: "Give the variable a name so later steps can read it." });
    }
    if (node.type === "sub_workflow" && !node.workflow) {
      problems.push({ node: node.id, message: "Pick the workflow to run." });
    }
    if (node.type !== "end" && out.length === 0 && node.type !== "trigger") {
      problems.push({ node: node.id, message: "This step has no link after it." });
    }
    if (node.type === "trigger" && out.length === 0) {
      problems.push({ node: node.id, message: "The trigger has no step after it." });
    }
  }

  // Reachable from the trigger, and able to reach an end.
  if (triggers.length === 1) {
    const seen = new Set<string>();
    const stack = [triggers[0]!.id];
    while (stack.length > 0) {
      const current = stack.pop()!;
      if (seen.has(current)) continue;
      seen.add(current);
      for (const link of outgoing.get(current) ?? []) stack.push(link.target);
    }
    for (const node of nodes) {
      if (!seen.has(node.id)) problems.push({ node: node.id, message: "This step cannot be reached from the trigger." });
    }
  }
  if (ends.length > 0) {
    const canEnd = new Set(ends.map((node) => node.id));
    let changed = true;
    while (changed) {
      changed = false;
      for (const link of edges) {
        if (canEnd.has(link.target) && !canEnd.has(link.source)) {
          canEnd.add(link.source);
          changed = true;
        }
      }
    }
    for (const node of nodes) {
      if (!canEnd.has(node.id)) problems.push({ node: node.id, message: "This step never reaches an End." });
    }
  }
  // One message per step is enough: "no link after it" also implies the step
  // cannot be reached and never reaches an end, so those are dropped.
  const byNode = new Set<string>();
  return problems.filter((problem) => {
    if (!problem.node) return true;
    if (byNode.has(problem.node)) return false;
    byNode.add(problem.node);
    return true;
  });
}

/** The key a step should have, derived from its name, unique among the others. */
export function keyFor(step: Step, nodes: Step[]): string {
  const base = slug(step.name || step.label || STEP_WORDS[step.type]);
  const taken = new Set(
    nodes.filter((node) => node.id !== step.id).map((node) => node.key ?? node.id),
  );
  if (step.key && !taken.has(step.key)) return step.key;
  return uniqueKey(base, taken);
}

/** A readable key from a name: "Create a task" -> create_a_task. */
export function slug(text: string): string {
  return (
    text
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 40) || "step"
  );
}

function uniqueKey(base: string, taken: Set<string>): string {
  if (!taken.has(base)) return base;
  let index = 2;
  while (taken.has(`${base}_${index}`)) index += 1;
  return `${base}_${index}`;
}

let counter = 0;
function newStepId(type: StepType): string {
  counter += 1;
  return `${type}_${Date.now().toString(36)}${counter}`;
}

type BuilderState = {
  definition: Definition;
  selected: string | null;
  version: number;
  note: string;
  /** True when the graph differs from the last saved version. */
  dirty: boolean;

  load: (definition: Definition, version: number) => void;
  setName: (name: string) => void;
  addStep: (type: StepType, position?: { x: number; y: number }) => void;
  removeStep: (id: string) => void;
  moveStep: (id: string, position: { x: number; y: number }) => void;
  updateStep: (id: string, patch: Partial<Step>) => void;
  select: (id: string | null) => void;
  connect: (source: string, target: string, branch?: Link["branch"]) => void;
  disconnect: (source: string, target: string) => void;
  setNote: (note: string) => void;
  markSaved: (version: number) => void;
  addInput: () => void;
  updateInput: (index: number, patch: Partial<Input>) => void;
  removeInput: (index: number) => void;
};

const EMPTY: Definition = {
  name: "New workflow",
  nodes: [
    { id: "trigger", type: "trigger", kind: "manual", label: "Trigger", position: { x: 60, y: 120 } },
    { id: "end", type: "end", label: "End", position: { x: 460, y: 120 } },
  ],
  edges: [{ source: "trigger", target: "end", branch: "normal" }],
};

export const useWorkflow = create<BuilderState>()(
  temporal(
    (set, get) => ({
      definition: EMPTY,
      selected: null,
      version: 0,
      note: "",
      dirty: false,

      load: (definition, version) =>
        set({
          definition: {
            ...definition,
            nodes: definition.nodes.map((node) => ({
              ...node,
              key: node.key || slug(node.name || node.label || STEP_WORDS[node.type]),
            })),
          },
          version,
          selected: null,
          dirty: false,
          note: "",
        }),

      setName: (name) => set((state) => ({ definition: { ...state.definition, name }, dirty: true })),

      addStep: (type, position) => {
        const state = get();
        const id = newStepId(type);
        const taken = new Set(state.definition.nodes.map((node) => node.key ?? node.id));
        const step: Step = {
          id,
          type,
          label: STEP_WORDS[type],
          // A new step is referenceable at once, without the author naming it.
          key: uniqueKey(slug(STEP_WORDS[type]), taken),
          position: position ?? { x: 200 + state.definition.nodes.length * 30, y: 200 },
        };
        if (type === "assistant") step.prompt = "";
        if (type === "condition") step.operator = "not_empty";
        if (type === "trigger") step.kind = "manual";
        set({
          definition: { ...state.definition, nodes: [...state.definition.nodes, step] },
          selected: id,
          dirty: true,
        });
      },

      removeStep: (id) =>
        set((state) => ({
          definition: {
            ...state.definition,
            nodes: state.definition.nodes.filter((node) => node.id !== id),
            edges: state.definition.edges.filter((link) => link.source !== id && link.target !== id),
          },
          selected: state.selected === id ? null : state.selected,
          dirty: true,
        })),

      moveStep: (id, position) =>
        set((state) => ({
          definition: {
            ...state.definition,
            nodes: state.definition.nodes.map((node) => (node.id === id ? { ...node, position } : node)),
          },
          dirty: true,
        })),

      updateStep: (id, patch) =>
        set((state) => {
          const nodes = state.definition.nodes.map((node) => {
            if (node.id !== id) return node;
            const next = { ...node, ...patch };
            // A renamed step takes a key from its new name, unless the author has
            // typed one of their own.
            if (patch.label !== undefined && patch.key === undefined && !node.keyLocked) {
              next.key = keyFor(next, state.definition.nodes);
            }
            // Only a key that differs from what the field showed locks it. The
            // inspector writes the value back on every change to other fields.
            if (patch.key !== undefined && patch.key !== (node.key ?? "")) {
              next.keyLocked = true;
            }
            return next;
          });
          return { definition: { ...state.definition, nodes }, dirty: true };
        }),

      select: (id) => set({ selected: id }),

      connect: (source, target, branch) => {
        const state = get();
        const from = state.definition.nodes.find((node) => node.id === source);
        if (!from || source === target) return;
        if (state.definition.edges.some((link) => link.source === source && link.target === target)) return;
        const kind = branch ?? (from.type === "condition" ? "yes" : from.type === "loop" ? "loop" : "normal");
        set({
          definition: {
            ...state.definition,
            edges: [...state.definition.edges, { source, target, branch: kind }],
          },
          dirty: true,
        });
      },

      disconnect: (source, target) =>
        set((state) => ({
          definition: {
            ...state.definition,
            edges: state.definition.edges.filter((link) => !(link.source === source && link.target === target)),
          },
          dirty: true,
        })),

      setNote: (note) => set({ note }),
      markSaved: (version) => set({ version, dirty: false, note: "" }),

      addInput: () =>
        set((state) => ({
          definition: {
            ...state.definition,
            variables: [...(state.definition.variables ?? []), { name: "", type: "text", required: false }],
          },
          dirty: true,
        })),

      updateInput: (index, patch) =>
        set((state) => {
          const variables = [...(state.definition.variables ?? [])];
          variables[index] = { ...variables[index], ...patch };
          return { definition: { ...state.definition, variables }, dirty: true };
        }),

      removeInput: (index) =>
        set((state) => ({
          definition: {
            ...state.definition,
            variables: (state.definition.variables ?? []).filter((_, at) => at !== index),
          },
          dirty: true,
        })),
    }),
    { limit: 50 },
  ),
);
