// The frame every screen sits inside: 218 / 200 / 64 px rail, 54 px top bar,
// one banner slot. Values from attachments/TRANSCRIPT.md "WINDOW LAYOUT".
import { useEffect, useState, type ReactNode } from "react";
import { Icon, type IconName } from "../components/Icon";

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

// Icons from ui/assets/icons (Lucide, 1.5 px). The design pairs every rail item
// with one; a rail of bare words is not the design.
const ICON: Record<Destination, IconName> = {
  chat: "message-square",
  tasks: "list-checks",
  notes: "sticky-note",
  calendar: "calendar",
  files: "folder",
  documents: "file-text",
  jobs: "cpu",
  runs: "history",
  workflows: "workflow",
  assistants: "bot",
  approvals: "shield-check",
  rules: "sliders-horizontal",
  audit: "scroll-text",
  memory: "brain",
  usage: "coins",
  models: "sparkles",
  settings: "settings",
};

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
  counts?: Partial<Record<Destination, number>>;
  onDisconnect: () => void;
  onOpenSearch: () => void;
  profileName?: string;
  onNavigate: (d: Destination) => void;
  title: string;
  connected: boolean;
  costToday?: number;
  banners: Banner[];
  children: ReactNode;
};

/** "Meera Iyer" -> "MI", for the avatar. */
function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

function Rail({
  items,
  active,
  counts,
  onNavigate,
}: {
  items: Destination[];
  active: Destination;
  counts: Partial<Record<Destination, number>>;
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
            <Icon name={ICON[item]} size="md" />
            <span className="rail-label">{LABEL[item]}</span>
            {counts[item] ? (
              <span className="rail-count" aria-label={`${counts[item]} waiting`}>
                {counts[item]}
              </span>
            ) : null}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Shell({ active, onNavigate, title, connected, costToday, counts = {}, onDisconnect, onOpenSearch, profileName = "", banners, children }: Props) {
  // Most serious first: rose > amber > purple > teal.
  const order = { rose: 0, amber: 1, purple: 2, teal: 3 } as const;
  const [first, ...rest] = [...banners].sort((a, b) => order[a.severity] - order[b.severity]);
  const [collapsed, setCollapsed] = useState(false);

  // Ctrl K (or Cmd K) opens the palette from anywhere in the app.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onOpenSearch();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onOpenSearch]);

  return (
    <div className={collapsed ? "shell rail-collapsed" : "shell"}>
      <nav className="rail" aria-label="Main">
        <div className="rail-brand">
          <span className="rail-logo">
            <img src="/assets/brand/logo-mark.svg" alt="" width={22} height={22} />
            <span>Lumi</span>
          </span>
          <button
            type="button"
            className="btn btn-ghost rail-toggle"
            aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            <Icon name={collapsed ? "chevron-right" : "chevron-left"} size="sm" />
          </button>
        </div>
        <Rail items={PRIMARY} active={active} counts={counts} onNavigate={onNavigate} />
        <Rail items={WORK} active={active} counts={counts} onNavigate={onNavigate} />
        <Rail items={TRUST} active={active} counts={counts} onNavigate={onNavigate} />
        <Rail items={SYSTEM} active={active} counts={counts} onNavigate={onNavigate} />
        <div className="rail-footer">
          <span className="rail-footer-user">
            <span className="avatar" aria-hidden="true">
              {initials(profileName) || <Icon name="user" size="sm" />}
            </span>
            <span className="rail-label">
              <strong>{profileName || "Local profile"}</strong>
              <span className="muted"> This computer only</span>
            </span>
          </span>
          <button
            type="button"
            className="btn btn-ghost rail-signout"
            onClick={onDisconnect}
            title="Forget the access token and return to Connect"
          >
            <Icon name="arrow-left" size="sm" />
            <span className="rail-label">Disconnect</span>
          </button>
        </div>
      </nav>

      <div className="main">
        <header className="topbar">
          <h1>{title}</h1>
          <button
            type="button"
            className="search-wrap search-trigger"
            onClick={onOpenSearch}
          >
            <Icon name="search" size="sm" />
            <span className="search-placeholder">Ask or search</span>
            <kbd className="kbd" aria-hidden="true">Ctrl K</kbd>
          </button>
          <span className={connected ? "pill pill-ok" : "pill pill-bad"}>
            <span aria-hidden="true">●</span> {connected ? "Connected" : "Not reachable"}
          </span>
          {costToday !== undefined ? (
            <span className="pill muted">{`$${costToday.toFixed(2)} today`}</span>
          ) : null}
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
