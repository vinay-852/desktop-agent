// Files · Allowed Folders & Browser. attachments/TRANSCRIPT.md section 03.
//
// The user decides which folders are reachable; the browser shows only those and
// explains clearly when something is outside. There is no native shell, so the
// path is typed and validated against the workspace list.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import type { FileEntry, Workspace } from "../lib/types";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return `Today ${date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
  }
  return date.toLocaleDateString(undefined, { weekday: "short" });
}

export function FilesScreen() {
  const [workspace, setWorkspace] = useState<string>("");
  const [path, setPath] = useState("");
  const [blocked, setBlocked] = useState<string | null>(null);

  const workspaces = useQuery({
    queryKey: ["workspaces"],
    queryFn: () => request<{ items: Workspace[] }>("/workspaces"),
  });

  const active = workspace || workspaces.data?.items[0]?.name || "";

  const listing = useQuery({
    queryKey: ["files", active, path],
    queryFn: () =>
      request<{ workspace: string; path: string; items: FileEntry[] }>(
        `/files?workspace=${encodeURIComponent(active)}&path=${encodeURIComponent(path)}`,
      ),
    enabled: Boolean(active),
  });

  const state = listing.isPending || !listing.data
    ? listing.isError
      ? ({
          status: "error",
          error: {
            code: "error",
            message:
              listing.error instanceof Error ? listing.error.message : "The folder could not be opened.",
          },
        } as const)
      : ({ status: "loading" } as const)
    : listing.data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data: listing.data } as const as {
          status: "ready";
          data: { workspace: string; path: string; items: FileEntry[] };
        });

  return (
    <section className="files">
      <header className="page-head">
        <div>
          <h2>Files</h2>
          <p className="muted">Browse only what you have allowed.</p>
        </div>
      </header>

      <div className="files-body">
        <aside className="folders">
          <h3>Folders Lumi may use</h3>
          <ul className="workspace-list">
            {(workspaces.data?.items ?? []).map((item) => (
              <li key={item.name}>
                <button
                  type="button"
                  className={item.name === active ? "workspace active" : "workspace"}
                  aria-current={item.name === active ? "true" : undefined}
                  onClick={() => {
                    setWorkspace(item.name);
                    setPath("");
                    setBlocked(null);
                  }}
                >
                  <span aria-hidden="true">📁</span>
                  <span>
                    <strong>{item.name}</strong>
                    <span className="muted">{item.path}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <p className="hint">
            Anything outside these folders is out of reach, for chat, assistants, workflows and the
            knowledge base.
          </p>
        </aside>

        <div className="browser">
          <nav className="crumbs" aria-label="Path">
            <button type="button" className="link" onClick={() => setPath("")}>
              {active || "—"}
            </button>
            {path
              ? path.split("/").filter(Boolean).map((part, index, all) => (
                  <span key={part}>
                    {" › "}
                    <button
                      type="button"
                      className="link"
                      onClick={() => setPath(all.slice(0, index + 1).join("/"))}
                    >
                      {part}
                    </button>
                  </span>
                ))
              : null}
          </nav>

          <ReadStateView
            state={state}
            errorTitle="That folder could not be opened"
            onRetry={() => void listing.refetch()}
            empty={{ title: "This folder is empty" }}
          >
            {(data) => (
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Size</th>
                    <th scope="col">Modified</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((entry) => (
                    <tr key={entry.name}>
                      <td>
                        {entry.type === "dir" ? (
                          <button
                            type="button"
                            className="link"
                            onClick={() => setPath(path ? `${path}/${entry.name}` : entry.name)}
                          >
                            <span aria-hidden="true">📁</span>{" "}
                            {entry.name}
                          </button>
                        ) : (
                          <span>
                            <span aria-hidden="true">📄</span>{" "}
                            {entry.name}
                          </span>
                        )}
                      </td>
                      <td className="muted">{entry.type === "dir" ? "—" : formatSize(entry.size)}</td>
                      <td className="muted">{formatDate(entry.modified)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </ReadStateView>

          {blocked ? (
            <div className="banner banner-amber" role="alert">
              <span>
                <strong>That folder is outside the folders you allowed.</strong> Opening {blocked} was
                blocked.
              </span>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}
