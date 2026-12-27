// The command palette behind the top-bar search and Ctrl K.
//
// It is a dialog with one input and grouped results, following the common
// pattern: the trigger shows the shortcut, results update on every keystroke,
// nothing typed yet shows where you can go, and the keyboard model is standard
// (arrows move, Enter opens, Escape closes). It searches the backend, which
// covers notes, tasks and messages, and it also offers the app's destinations.
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { Icon, type IconName } from "./Icon";

export type PaletteTarget =
  | { kind: "destination"; id: string; label: string; hint: string; icon: IconName }
  | { kind: "hit"; id: string; label: string; hint: string; snippet: string };

type Hit = { kind: string; id: string; title: string; snippet: string };

const DESTINATIONS: { id: string; label: string; hint: string; icon: IconName }[] = [
  { id: "chat", label: "Chat", hint: "Talk to Lumi", icon: "message-square" },
  { id: "tasks", label: "Tasks", hint: "Your work", icon: "list-checks" },
  { id: "notes", label: "Notes", hint: "What you have written", icon: "sticky-note" },
  { id: "calendar", label: "Calendar", hint: "Your week", icon: "calendar" },
  { id: "files", label: "Files", hint: "Folders Lumi may use", icon: "folder" },
  { id: "documents", label: "Documents", hint: "The knowledge index", icon: "file-text" },
  { id: "jobs", label: "Jobs", hint: "Background work", icon: "cpu" },
  { id: "runs", label: "Runs", hint: "Workflow runs", icon: "history" },
  { id: "workflows", label: "Workflows", hint: "Build and run a workflow", icon: "workflow" },
  { id: "assistants", label: "Assistants", hint: "Who can help", icon: "bot" },
  { id: "approvals", label: "Approvals", hint: "Actions waiting for you", icon: "shield-check" },
  { id: "rules", label: "Rules", hint: "What Lumi may do", icon: "sliders-horizontal" },
  { id: "audit", label: "Audit log", hint: "Every change", icon: "scroll-text" },
  { id: "memory", label: "Memory", hint: "What Lumi remembers", icon: "brain" },
  { id: "usage", label: "Usage & cost", hint: "What the models cost", icon: "coins" },
  { id: "models", label: "Models", hint: "Providers and prices", icon: "sparkles" },
  { id: "settings", label: "Settings", hint: "Where values come from", icon: "settings" },
];

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  onOpenHit,
}: {
  open: boolean;
  onClose: () => void;
  onNavigate: (destination: string) => void;
  onOpenHit?: (hit: { kind: string; id: string }) => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(0);
    // Focus after the dialog paints, so typing works immediately.
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [open]);

  const trimmed = query.trim();
  const hits = useQuery({
    queryKey: ["palette-search", trimmed],
    queryFn: () => request<{ items: Hit[]; count: number }>(`/search?q=${encodeURIComponent(trimmed)}&limit=8`),
    enabled: open && trimmed.length >= 2,
  });

  const items: PaletteTarget[] = useMemo(() => {
    const matchingDestinations = DESTINATIONS.filter((destination) =>
      trimmed.length === 0
        ? true
        : `${destination.label} ${destination.hint}`.toLowerCase().includes(trimmed.toLowerCase()),
    ).map((destination) => ({ kind: "destination" as const, ...destination }));

    const found = (hits.data?.items ?? []).map((hit) => ({
      kind: "hit" as const,
      id: `${hit.kind}:${hit.id}`,
      label: hit.title || "(untitled)",
      hint: hit.kind,
      snippet: hit.snippet,
      raw: hit,
    }));

    return [...matchingDestinations, ...found];
  }, [trimmed, hits.data]);

  // Keep the active row inside the list as results change.
  useEffect(() => setActive(0), [trimmed]);

  const choose = (item: PaletteTarget) => {
    if (item.kind === "destination") onNavigate(item.id);
    else {
      const raw = (item as PaletteTarget & { raw: Hit }).raw;
      onOpenHit?.({ kind: raw.kind, id: raw.id });
      // A note hit opens Notes; a task hit opens Tasks.
      onNavigate(raw.kind === "note" ? "notes" : raw.kind === "task" ? "tasks" : "chat");
    }
    onClose();
  };

  if (!open) return null;

  return (
    <div
      className="command-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="command-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Search and go to"
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
          }
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setActive((index) => Math.min(index + 1, items.length - 1));
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            setActive((index) => Math.max(index - 1, 0));
          }
          if (event.key === "Enter") {
            event.preventDefault();
            const item = items[active];
            if (item) choose(item);
          }
        }}
      >
        <div className="command-input">
          <Icon name="search" size="sm" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search notes, tasks and messages, or type a page"
            aria-label="Search"
            aria-controls="palette-results"
            aria-activedescendant={items[active] ? `palette-item-${active}` : undefined}
            role="combobox"
            aria-expanded="true"
          />
          <kbd className="kbd">Esc</kbd>
        </div>

        <ul id="palette-results" role="listbox" aria-label="Results" className="command-results">
          {items.length === 0 ? (
            <li className="command-empty">
              {hits.isFetching
                ? "Searching…"
                : trimmed.length >= 2
                  ? `Nothing matches “${trimmed}”. Try fewer words.`
                  : "Type at least two letters to search your notes and tasks."}
            </li>
          ) : null}
          {items.map((item, index) => (
            <li
              key={item.kind === "destination" ? `d-${item.id}` : item.id}
              id={`palette-item-${index}`}
              role="option"
              aria-selected={index === active}
              className={index === active ? "command-item active" : "command-item"}
              onMouseEnter={() => setActive(index)}
              onMouseDown={(event) => {
                event.preventDefault();
                choose(item);
              }}
            >
              <Icon name={item.kind === "destination" ? item.icon : "file-text"} size="sm" />
              <span className="command-text">
                <strong>{item.label}</strong>
                <span className="muted">
                  {item.kind === "hit" ? item.snippet || item.hint : item.hint}
                </span>
              </span>
              {item.kind === "hit" ? <span className="badge badge-p3">{item.hint}</span> : null}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
