// Tasks · List & Editor. attachments/TRANSCRIPT.md "Tasks · List & Editor".
//
// The backend does the search, sort and paging, so the table is server-driven.
// Every read goes through the shared six-state renderer and every write through
// the shared five-phase hook.
import { useState } from "react";
import { ReadStateView } from "../components/states/ReadStateView";
import { SaveStatus } from "../components/write/SaveStatus";
import { keys, useList, useWrite } from "../lib/queries";
import { Icon } from "../components/Icon";
import type { Task } from "../lib/types";

const PRIORITY: Record<number, string> = { 1: "High", 2: "Medium", 3: "Low" };

function formatDue(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  if (sameDay) return "Today";
  return date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

type Update = { id: string; version: number; title: string; details: string };
type Create = { title: string; details: string; priority: number };

export function TasksScreen() {
  const [status, setStatus] = useState<string>("open");
  const [selected, setSelected] = useState<Task | null>(null);
  const [creating, setCreating] = useState(false);
  const [draftTitle, setDraftTitle] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("due");

  // "open" is the default view, not a filter: an empty result there means there
  // is no work, which is the empty state. Choosing Done or All is a narrowing of
  // the same list, so an empty result is also "empty", not "no results".
  // Only a search term would make it "noResults", and tasks has none in M2.
  const list = useList<Task>(keys.tasks({ status, sort }), "/tasks", { status, limit: 50 }, search);

  // Creating a task is a POST with no version, so it has its own write.
  const create = useWrite<Create, Task>({
    path: () => "/tasks",
    method: "POST",
    body: (input) => ({ title: input.title, details: input.details, priority: input.priority }),
    invalidate: () => [keys.tasks({ status })],
  });

  const complete = useWrite<{ id: string; done: boolean }, Task>({
    path: (input) => `/tasks/${input.id}/${input.done ? "complete" : "reopen"}`,
    method: "POST",
    body: () => ({}),
    invalidate: () => [keys.tasks({ status })],
  });
  const toggle = (task: Task) => complete.run({ id: task.id, done: task.status !== "done" });

  const update = useWrite<Update, Task>({
    path: (input) => `/tasks/${input.id}`,
    method: "PATCH",
    body: (input) => ({ title: input.title, details: input.details, version: input.version }),
    version: (input) => input.version,
    invalidate: () => [keys.tasks({ status })],
  });

  return (
    <section className="tasks">
      <header className="page-head">
        <div>
          <h2 className="visually-hidden">Tasks</h2>
          <p className="muted">
            {list.status === "ready" ? `${list.data.count} shown` : "Loading…"}
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
            <Icon name="plus" size="sm" /> New task
          </button>
        </div>
      </header>

      <div className="filter-bar">
        <span className="search-wrap">
          <Icon name="search" size="sm" />
          <input
            aria-label="Search tasks"
            placeholder="Search tasks…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </span>
        {(
          [
            ["open", "Open"],
            ["", "All"],
            ["done", "Done"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={label}
            type="button"
            className={status === value ? "chip chip-active" : "chip"}
            aria-pressed={status === value}
            onClick={() => setStatus(value)}
          >
            {label}
          </button>
        ))}
        <label className="field-inline">
          Sort
          <select value={sort} onChange={(event) => setSort(event.target.value)}>
            <option value="due">Due date ↑</option>
            <option value="title">Title</option>
            <option value="priority">Priority</option>
          </select>
        </label>
        {search || status !== "open" ? (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              setSearch("");
              setStatus("open");
            }}
          >
            Clear filters
          </button>
        ) : null}
      </div>

      <div className="tasks-body">
        <ReadStateView
          state={list}
          errorTitle="Could not load tasks"
          onRetry={list.refetch}
          empty={{
            title: "No tasks yet",
            hint: "Add one, or ask Lumi in Chat.",
            action: (
              <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
                New task
              </button>
            ),
          }}
        >
          {(data) => (
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">
                    <span className="visually-hidden">Done</span>
                  </th>
                  <th scope="col">Task</th>
                  <th scope="col">Project</th>
                  <th scope="col">Due</th>
                  <th scope="col">Priority</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((task) => (
                  <tr
                    key={task.id}
                    className={selected?.id === task.id ? "row-selected" : undefined}
                    onClick={() => setSelected(task)}
                  >
                    <td>
                      <input
                        type="checkbox"
                        checked={task.status === "done"}
                        aria-label={`Mark ${task.title} ${task.status === "done" ? "not done" : "done"}`}
                        onChange={() => void toggle(task)}
                      />
                    </td>
                    <td>
                      <button type="button" className="link" onClick={() => setSelected(task)}>
                        {task.title}
                      </button>
                    </td>
                    <td className="muted">{task.project_id ?? "—"}</td>
                    <td>{formatDue(task.due_at)}</td>
                    <td>
                      <span className={`badge badge-p${task.priority}`}>
                        <span aria-hidden="true">●</span>
                        {PRIORITY[task.priority] ?? task.priority}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </ReadStateView>

        {list.status === "ready" ? (
          <p className="list-footer muted">
            {list.data.count} shown · sorted by {sort === "due" ? "due date" : sort}
          </p>
        ) : null}

        {creating ? (
          <aside className="editor" aria-label="New task">
            <div className="editor-head">
              <h3>New task</h3>
              <button type="button" className="btn btn-ghost" onClick={() => setCreating(false)}>
                Close
              </button>
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                if (!draftTitle.trim()) return;
                void create.run({ title: draftTitle.trim(), details: "", priority: 3 });
                setDraftTitle("");
                setCreating(false);
              }}
            >
              <label htmlFor="new-task-title">Title *</label>
              <input
                id="new-task-title"
                value={draftTitle}
                onChange={(event) => setDraftTitle(event.target.value)}
                autoFocus
              />
              <SaveStatus state={create.state} />
              <div className="editor-actions">
                <button type="button" className="btn" onClick={() => setCreating(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={!draftTitle.trim()}>
                  Create task
                </button>
              </div>
            </form>
          </aside>
        ) : null}

        {selected ? (
          <aside className="editor" aria-label="Edit task">
            <div className="editor-head">
              <h3>Edit task</h3>
              <button type="button" className="btn btn-ghost" onClick={() => setSelected(null)}>
                Close
              </button>
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void update.run({
                  id: selected.id,
                  version: selected.version,
                  title: selected.title,
                  details: selected.details,
                });
              }}
            >
              <label htmlFor="task-title">Title *</label>
              <input
                id="task-title"
                value={selected.title}
                onChange={(event) => setSelected({ ...selected, title: event.target.value })}
              />
              <label htmlFor="task-details">Notes</label>
              <textarea
                id="task-details"
                maxLength={2000}
                value={selected.details}
                onChange={(event) => setSelected({ ...selected, details: event.target.value })}
              />
              <p className="hint">Notes are limited to 2000 characters.</p>
              <p className="hint">Version {selected.version}</p>

              <SaveStatus state={update.state} onRetry={() => update.reset()} />

              <div className="editor-actions">
                <button type="button" className="btn" onClick={() => setSelected(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary">
                  Save
                </button>
              </div>
            </form>
          </aside>
        ) : null}
      </div>
    </section>
  );
}
