// File preview. Everything renders locally: nothing is uploaded, and the same
// rules the security research settled on apply.
//
//   images      an <img> pointed at a blob URL
//   SVG         also an <img>, which does not run scripts inside the file
//   PDF         the browser's own viewer in an iframe
//   Markdown    the sanitised renderer the app already uses for model output
//   HTML        a sandboxed iframe with no same-origin, so it cannot reach Lumi
//   text, code, JSON, CSV   shown as text, never interpreted
//
// Anything else is offered as a download rather than guessed at.
import { useEffect, useMemo, useState } from "react";
import { tokenStore } from "../lib/api";
import { SafeMarkdown } from "./SafeMarkdown";
import { Icon } from "./Icon";

export type PreviewKind = "image" | "pdf" | "markdown" | "html" | "text" | "none";

const TEXT_LIMIT = 400_000;

export function previewKind(name: string): PreviewKind {
  const ext = name.toLowerCase().split(".").pop() ?? "";
  if (["png", "jpg", "jpeg", "gif", "webp", "bmp", "avif", "svg"].includes(ext)) return "image";
  if (ext === "pdf") return "pdf";
  if (["md", "markdown", "mdx"].includes(ext)) return "markdown";
  if (["html", "htm"].includes(ext)) return "html";
  if (
    [
      "txt", "log", "json", "yaml", "yml", "toml", "ini", "csv", "tsv",
      "js", "ts", "tsx", "jsx", "py", "sh", "css", "sql", "xml", "conf",
    ].includes(ext)
  ) {
    return "text";
  }
  return "none";
}

function mimeFor(kind: PreviewKind, name: string): string {
  if (kind === "image") {
    const ext = name.toLowerCase().split(".").pop() ?? "";
    if (ext === "svg") return "image/svg+xml";
    if (ext === "png") return "image/png";
    if (ext === "gif") return "image/gif";
    if (ext === "webp") return "image/webp";
    return "image/jpeg";
  }
  if (kind === "pdf") return "application/pdf";
  if (kind === "html") return "text/html";
  return "text/plain";
}

export function FilePreview({
  workspace,
  path,
  name,
  onClose,
}: {
  workspace: string;
  path: string;
  name: string;
  onClose: () => void;
}) {
  const kind = previewKind(name);
  const [body, setBody] = useState<string | null>(null);
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(kind !== "none");

  const url = useMemo(
    () => `/api/v1/files/content?workspace=${encodeURIComponent(workspace)}&path=${encodeURIComponent(path)}`,
    [workspace, path],
  );

  useEffect(() => {
    let revoked: string | null = null;
    let cancelled = false;
    setBody(null);
    setObjectUrl(null);
    setError("");
    setLoading(kind !== "none");
    if (kind === "none") return;

    (async () => {
      try {
        const token = tokenStore.get();
        const response = await fetch(url, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (kind === "text" || kind === "markdown" || kind === "html") {
          const text = await response.text();
          if (cancelled) return;
          setBody(text.slice(0, TEXT_LIMIT));
        } else {
          const blob = await response.blob();
          if (cancelled) return;
          // The blob is given the type the viewer expects, so a mislabelled file
          // cannot be interpreted as something else.
          const typed = new Blob([blob], { type: mimeFor(kind, name) });
          revoked = URL.createObjectURL(typed);
          setObjectUrl(revoked);
        }
      } catch (cause) {
        if (!cancelled) setError((cause as Error).message || "Could not read the file.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
      if (revoked) URL.revokeObjectURL(revoked);
    };
  }, [url, kind, name]);

  return (
    <aside className="preview" aria-label={`Preview of ${name}`}>
      <div className="preview-head">
        <span className="preview-title" title={path}>
          {name}
        </span>
        <a className="btn btn-ghost" href={url} download={name}>
          <Icon name="download" size="sm" /> Download
        </a>
        <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Close preview">
          <Icon name="x" size="sm" />
        </button>
      </div>

      <div className="preview-body">
        {error ? (
          <p className="field-error" role="alert">
            {error}
          </p>
        ) : kind === "none" ? (
          <p className="muted">This kind of file has no preview. You can download it.</p>
        ) : loading ? (
          <p className="muted">Loading…</p>
        ) : kind === "image" && objectUrl ? (
          <img className="preview-image" src={objectUrl} alt={name} />
        ) : kind === "pdf" && objectUrl ? (
          <iframe className="preview-frame" title={name} src={objectUrl} />
        ) : kind === "html" && body !== null ? (
          // A sandbox with no same-origin: the page is an opaque origin, so it
          // cannot read this document, its storage or the API.
          <iframe
            className="preview-frame"
            title={name}
            sandbox=""
            srcDoc={body}
            referrerPolicy="no-referrer"
          />
        ) : kind === "markdown" && body !== null ? (
          <div className="preview-markdown">
            <SafeMarkdown>{body}</SafeMarkdown>
          </div>
        ) : body !== null ? (
          <pre className="preview-text">{body}</pre>
        ) : null}
      </div>
    </aside>
  );
}
