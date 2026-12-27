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
