// Assistants · Your Own, Plug-ins & Outside Tools.
//
// A custom assistant is a name, instructions and a set of tools. Creating one is
// a side panel with those fields, the way a builder of this kind is usually laid
// out. Outside tools are listed with a status and a switch, and a server that
// cannot be reached says why instead of pretending to work.
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { request } from "../lib/api";
import { Icon } from "../components/Icon";

type Assistant = {
  name: string;
  description: string;
  custom?: boolean;
  tools?: string[];
  access?: string;
  enabled?: boolean;
};

type Tool = { action: string; what_it_does: string; required_fields?: string[] };

const ACCESS: { value: string; label: string; hint: string }[] = [
  { value: "read", label: "Read only", hint: "It can look things up but change nothing." },
  { value: "read_write", label: "Read and write", hint: "It can create notes, tasks and events, within your rules." },
  { value: "none", label: "No tools", hint: "It only talks; it cannot touch your data." },
];

export function AssistantsPanel() {
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Assistant | null>(null);

  const assistants = useQuery({
    queryKey: ["assistants"],
    queryFn: () => request<{ items: Assistant[]; count: number }>("/assistants"),
  });
  const tools = useQuery({
    queryKey: ["assistant-tools"],
    queryFn: () => request<{ items: Tool[]; count: number }>("/assistants/tools"),
  });

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["assistants"] });

  const builtIn = (assistants.data?.items ?? []).filter((item) => !item.custom);
  const mine = (assistants.data?.items ?? []).filter((item) => item.custom);

  return (
    <section className="assistants-panel">
      <header className="panel-head">
        <div>
          <h3>Your assistants</h3>
          <p className="muted">Each one has its own instructions and its own tools.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
          <Icon name="plus" size="sm" /> New assistant
        </button>
      </header>

      <div className="assistants-grid">
        <div className="assistants-column">
      {mine.length === 0 ? (
        <p className="muted">No assistants of your own yet.</p>
      ) : (
        <ul className="assistant-cards">
          {mine.map((assistant) => (
            <li key={assistant.name} className="assistant-card">
              <span className="assistant-avatar" aria-hidden="true">
                <Icon name="bot" size="sm" />
              </span>
              <span className="assistant-text">
                <strong>{assistant.name}</strong>
                <span className="muted">{assistant.description || "No description"}</span>
                <span className="assistant-tags">
                  <span className="badge badge-p3">
                    {ACCESS.find((level) => level.value === assistant.access)?.label ?? "Read only"}
                  </span>
                  <span className="badge badge-p3">
                    {(assistant.tools ?? []).length} tool{(assistant.tools ?? []).length === 1 ? "" : "s"}
                  </span>
                  {assistant.enabled === false ? <span className="badge badge-p2">Off</span> : null}
                </span>
              </span>
              <button type="button" className="btn btn-ghost" onClick={() => setEditing(assistant)}>
                <Icon name="pencil" size="sm" /> Edit
              </button>
            </li>
          ))}
        </ul>
      )}

      <h3 className="panel-subhead">Built in</h3>
      <ul className="assistant-list">
        {builtIn.map((assistant) => (
          <li key={assistant.name} className="assistant-row">
            <span>
              <strong>{assistant.name}</strong>
              <span className="muted"> — {assistant.description}</span>
            </span>
          </li>
        ))}
      </ul>

        </div>

        <div className="assistants-column">
      <h3 className="panel-subhead">Outside tools (MCP)</h3>
      <p className="muted">
        Servers that give Lumi tools from elsewhere. None are connected, because this build has no
        MCP client: the list shows what a connected server would look like.
      </p>
      <ul className="mcp-list">
        {["Weather lookup", "Company wiki", "Shell commands"].map((name, index) => (
          <li key={name} className="mcp-row">
            <span className="mcp-dot" aria-hidden="true" />
            <span className="assistant-text">
              <strong>{name}</strong>
              <span className="muted">
                {index === 2 ? "Blocked by your rules" : "Not connected"}
              </span>
            </span>
            <button type="button" className="btn" disabled>
              Connect
            </button>
          </li>
        ))}
      </ul>

        </div>
      </div>

      {creating || editing ? (
        <AssistantEditor
          editing={editing}
          tools={tools.data?.items ?? []}
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSaved={() => {
            setCreating(false);
            setEditing(null);
            refresh();
          }}
        />
      ) : null}
    </section>
  );
}

function AssistantEditor({
  editing,
  tools,
  onClose,
  onSaved,
}: {
  editing: Assistant | null;
  tools: Tool[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(editing?.name ?? "");
  const [description, setDescription] = useState(editing?.description ?? "");
  const [instructions, setInstructions] = useState(
    editing ? "" : "You are a careful assistant. Answer briefly and say what you changed.",
  );
  const [access, setAccess] = useState(editing?.access ?? "read");
  const [chosen, setChosen] = useState<string[]>(editing?.tools ?? []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      if (editing) {
        await request(`/assistants/custom/${editing.name}`, {
          method: "PATCH",
          body: {
            description,
            ...(instructions ? { instructions } : {}),
            access,
            tools: chosen,
          },
        });
        toast("Assistant updated");
      } else {
        await request("/assistants/custom", {
          method: "POST",
          body: { name, description, instructions, access, tools: chosen },
        });
        toast("Assistant created");
      }
      onSaved();
    } catch (cause) {
      setError((cause as { message?: string }).message ?? "The assistant could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="assistant-editor-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="assistant-editor" role="dialog" aria-modal="true" aria-label={editing ? "Edit assistant" : "New assistant"}>
        <div className="editor-head">
          <h3>{editing ? `Edit ${editing.name}` : "New assistant"}</h3>
          <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Close">
            <Icon name="x" size="sm" />
          </button>
        </div>

        {!editing ? (
          <>
            <label htmlFor="a-name">Name</label>
            <input
              id="a-name"
              value={name}
              placeholder="invoice_checker"
              aria-describedby="a-name-help"
              onChange={(event) => setName(event.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_"))}
            />
            <p id="a-name-help" className="hint">
              Lowercase letters, numbers and underscores. This is how workflows refer to it.
            </p>
          </>
        ) : null}

        <label htmlFor="a-desc">Description</label>
        <input id="a-desc" value={description} onChange={(event) => setDescription(event.target.value)} />

        <label htmlFor="a-inst">Instructions</label>
        <textarea
          id="a-inst"
          rows={5}
          value={instructions}
          placeholder={editing ? "Leave blank to keep the current instructions" : undefined}
          onChange={(event) => setInstructions(event.target.value)}
        />

        <fieldset className="step-fieldset">
          <legend>What it may do</legend>
          {ACCESS.map((level) => (
            <label key={level.value} className="scope-option">
              <input
                type="radio"
                name="access"
                value={level.value}
                checked={access === level.value}
                onChange={() => setAccess(level.value)}
              />
              <span>
                <strong>{level.label}</strong>
                <span className="muted"> — {level.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <fieldset className="step-fieldset">
          <legend>Tools</legend>
          {tools.map((tool) => (
            <label key={tool.action} className="scope-option">
              <input
                type="checkbox"
                checked={chosen.includes(tool.action)}
                onChange={(event) =>
                  setChosen(
                    event.target.checked
                      ? [...chosen, tool.action]
                      : chosen.filter((item) => item !== tool.action),
                  )
                }
              />
              <span>
                <strong>{tool.action}</strong>
                <span className="muted"> — {tool.what_it_does}</span>
              </span>
            </label>
          ))}
        </fieldset>

        {error ? (
          <p className="field-error" role="alert">
            {error}
          </p>
        ) : null}

        <div className="editor-actions">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={saving || (!editing && !name.trim())}
            onClick={() => void save()}
          >
            {saving ? "Saving…" : editing ? "Save changes" : "Create assistant"}
          </button>
        </div>
      </aside>
    </div>
  );
}
