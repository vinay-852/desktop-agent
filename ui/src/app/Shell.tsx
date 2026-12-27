// The frame every screen sits inside: 218 / 200 / 64 px rail, 54 px top bar,
// one banner slot. Values from attachments/TRANSCRIPT.md "WINDOW LAYOUT".
import type { ReactNode } from "react";

export type Destination =
  | "chat"
  | "tasks"
  | "notes"
  | "calendar"
  | "files"
  | "documents"
  | "jobs"
  | "runs"
  | "workflows"
  | "assistants"
  | "approvals"
  | "rules"
  | "audit"
  | "memory"
  | "usage"
  | "models"
  | "settings";

const PRIMARY: Destination[] = ["chat", "tasks", "notes", "calendar", "files"];
const WORK: Destination[] = ["documents", "jobs", "runs", "workflows", "assistants"];
const TRUST: Destination[] = ["approvals", "rules", "audit", "memory"];
const SYSTEM: Destination[] = ["usage", "models", "settings"];

const LABEL: Record<Destination, string> = {
  chat: "Chat",
  tasks: "Tasks",
  notes: "Notes",
  calendar: "Calendar",
  files: "Files",
  documents: "Documents",
  jobs: "Jobs",
  runs: "Runs",
  workflows: "Workflows",
  assistants: "Assistants",
  approvals: "Approvals",
  rules: "Rules",
  audit: "Audit",
  memory: "Memory",
  usage: "Usage & cost",
  models: "Models",
  settings: "Settings",
};

export type Banner = {
  id: string;
  severity: "rose" | "amber" | "purple" | "teal";
  message: string;
  action?: { label: string; onClick: () => void };
};

type Props = {
  active: Destination;
  onNavigate: (d: Destination) => void;
  title: string;
  connected: boolean;
  banners: Banner[];
  children: ReactNode;
};

function Rail({
  items,
  active,
  onNavigate,
}: {
  items: Destination[];
  active: Destination;
  onNavigate: (d: Destination) => void;
}) {
  return (
    <ul className="rail-group">
      {items.map((item) => (
        <li key={item}>
          <button
            type="button"
            className={item === active ? "rail-item active" : "rail-item"}
            aria-current={item === active ? "page" : undefined}
            onClick={() => onNavigate(item)}
          >
            <span className="rail-label">{LABEL[item]}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Shell({ active, onNavigate, title, connected, banners, children }: Props) {
  // Most serious first: rose > amber > purple > teal.
  const order = { rose: 0, amber: 1, purple: 2, teal: 3 } as const;
  const [first, ...rest] = [...banners].sort((a, b) => order[a.severity] - order[b.severity]);

  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <div className="rail-brand">Lumi</div>
        <Rail items={PRIMARY} active={active} onNavigate={onNavigate} />
        <Rail items={WORK} active={active} onNavigate={onNavigate} />
        <Rail items={TRUST} active={active} onNavigate={onNavigate} />
        <Rail items={SYSTEM} active={active} onNavigate={onNavigate} />
        <div className="rail-footer">
          <span className="avatar" aria-hidden="true">MI</span>
          <span>
            <strong>Meera Iyer</strong>
            <span className="muted">Local profile</span>
          </span>
        </div>
      </nav>

      <div className="main">
        <header className="topbar">
          <h1>{title}</h1>
          <input className="search" placeholder="Ask or search" aria-label="Search" />
          <span className={connected ? "pill pill-ok" : "pill pill-bad"}>
            <span aria-hidden="true">●</span> {connected ? "Connected" : "Not reachable"}
          </span>
          {rest.length > 0 ? <span className="pill muted">+{rest.length} more</span> : null}
        </header>

        {first ? (
          <div className={`banner banner-${first.severity}`} role="status">
            <span>{first.message}</span>
            {first.action ? (
              <button type="button" className="btn btn-ghost" onClick={first.action.onClick}>
                {first.action.label}
              </button>
            ) : null}
          </div>
        ) : null}

        <main className="content">{children}</main>
      </div>
    </div>
  );
}
