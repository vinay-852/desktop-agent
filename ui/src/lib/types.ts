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
  running: number;
  waiting: number;
  failed: number;
  finished: number;
  paused: boolean;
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
