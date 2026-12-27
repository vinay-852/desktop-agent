// The record shapes the API returns. Kept in one place so the UI and the tests
// agree with `src/desktop_assistant/storage/models.py`.

export type Task = {
  id: string;
  title: string;
  details: string;
  status: string;
  priority: number;
  project_id: string | null;
  due_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  version: number;
};

export type Note = {
  id: string;
  title: string;
  body: string;
  project_id: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  version: number;
  pinned: boolean;
};

// Every list endpoint answers with this envelope.
export type Collection<T> = { items: T[]; count: number };

// One event or series instance, already expanded by the backend. The client
// never computes an occurrence: it renders what the server returns.
export type Occurrence = {
  event_id: string;
  series_id: string | null;
  title: string;
  start: string;
  end: string | null;
  local_start: string;
  local_end: string | null;
  timezone: string;
  location: string;
  is_exception: boolean;
};

export type Conflict = { first: string; second: string; start: string; end: string };

export type CalendarWindow = {
  items: Occurrence[];
  count: number;
  conflicts: Conflict[];
};

export type Workspace = { name: string; path: string };

export type FileEntry = {
  name: string;
  type: "dir" | "file";
  size: number;
  modified: string;
};

export type Recurrence = {
  freq: "daily" | "weekly" | "monthly";
  interval?: number;
  count?: number;
  until?: string;
  byweekday?: string[];
  timezone?: string;
};

export type Job = {
  id: string;
  kind: string;
  status: string;
  priority: number;
  progress: number;
  attempts: number;
  max_attempts: number;
  error: string | null;
  created_at: string;
  updated_at: string;
  payload: Record<string, unknown>;
};

export type QueueState = {
  counts: { queued: number; running: number; succeeded: number; failed: number; dead: number; cancelled: number };
  oldest_ready: string | null;
  total: number;
  paused: boolean;
  paused_kinds: string[];
  workers: number;
};

export type Upload = {
  id: string;
  workspace: string;
  path: string;
  size: number;
  received: number;
  status: string;
};

export type ModelRecord = {
  name: string;
  provider: string;
  model_id: string;
  base_url: string;
  input_price: number;
  output_price: number;
  context_window: number;
  strength: number;
  enabled: boolean;
  kind: string;
  key_configured: boolean;
};

export type ModelsResponse = { items: ModelRecord[]; default: string | null; fallbacks: string[] };

export type CallRecord = {
  id: number;
  model: string;
  provider: string;
  status: string;
  attempt: number;
  error_kind: string | null;
  error: string | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  duration_ms: number | null;
  usage_estimated: boolean;
  conversation_id: string | null;
  assistant: string;
  created_at: string;
};

export type CostTotals = {
  calls: number;
  failed: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  by_model: { model: string; calls: number; cost_usd: number }[];
};

export type IndexedDocument = {
  id: string;
  workspace: string;
  path: string;
  kind: string;
  status: string;
  chunks: number;
  error: string | null;
  indexed_at: string | null;
};

export type IndexStatus = {
  documents?: number;
  chunks?: number;
  by_status?: Record<string, number>;
  documents_detail: IndexedDocument[];
};

export type Contradiction = {
  id: number;
  question: string;
  document_a: string;
  chunk_a: number;
  document_b: string;
  chunk_b: number;
  explanation: string;
  status: "open" | "dismissed";
  created_at: string;
};

export type Source = {
  document: string;
  path?: string;
  chunk?: number;
  excerpt?: string;
  score?: number;
};

export type AskResponse = {
  reply: string;
  found: boolean;
  sources: Source[];
  conflicts: Contradiction[];
  usage: { model: string; tokens_in: number; tokens_out: number; cost_usd: number };
};

export type EvalRun = {
  id: number;
  ran_at: string;
  k: number;
  questions: number;
  recall: number;
  mrr: number;
  details: string;
};

export type WorkflowRun = {
  id: string;
  kind: string;
  status: string;
  input: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  partial: boolean;
  parent_id: string | null;
  branch_of_step: number | null;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
};

export type WorkflowStep = {
  id: number;
  run_id: string;
  seq: number;
  node: string;
  /** What the step produced: a label, a short detail, and its type. */
  state: { label?: string; detail?: string; type?: string } | string;
  status: string;
  error: string | null;
  created_at: string;
};

export type RunCompare = {
  left: { id: string; status: string; result: Record<string, unknown>; partial: boolean };
  right: { id: string; status: string; result: Record<string, unknown>; partial: boolean };
  differing_keys: string[];
};

export type Memory = {
  id: string;
  kind: string;
  subject: string;
  content: string;
  confidence: number;
  source_type: string;
  source_ref: string;
  status: string;
  last_confirmed_at: string | null;
  created_at: string;
};

export type MemoryExplain = {
  memory: Memory;
  provenance: {
    source_type: string;
    source_ref: string;
    confidence: number;
    created_at: string;
    last_confirmed_at: string | null;
    history: { version: number; kind: string; at: string; actor: string | null }[];
  };
  conflicts: { id: number; memory_a: string; memory_b: string; status: string }[];
};

export type MeetingTrend = { owner: string; open: number; done: number };

export type Approval = {
  id: string;
  assistant: string;
  action: string;
  args: Record<string, unknown>;
  reason: string;
  status: string;
  conversation_id: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
  decided_at: string | null;
};

export type AuditEntry = {
  id: number;
  seq: number;
  at: string;
  actor: string;
  action: string;
  target: string;
  outcome: string;
  detail: string;
  prev_hash: string;
  hash: string;
};

export type AuditVerify = {
  valid: boolean;
  entries: number;
  broken_at?: number;
  reason?: string;
};

export type Alert = {
  id: number;
  kind: string;
  message: string;
  detail: string;
  status: string;
  created_at: string;
  acknowledged_at: string | null;
};

export type DataSummary = Record<string, unknown>;

export type AssistantInfo = { name: string; description: string };

export type AssistantReply = {
  reply: string;
  conversation_id: string | null;
  model: string;
  usage: { tokens_in: number; tokens_out: number; cost_usd: number };
  attempts?: unknown[];
  tools_used?: string[];
  sources?: unknown[];
  conflicts?: unknown[];
  dry_run?: boolean;
  warnings?: string[];
};

export type GraphNode = { id: string; label: string; kind: "trigger" | "assistant" | "condition" | "loop" | "subworkflow" | "end" };
export type GraphEdge = { from: string; to: string; kind: "normal" | "yes" | "no" };
export type WorkflowGraph = { kind: string; title: string; nodes: GraphNode[]; edges: GraphEdge[] };
