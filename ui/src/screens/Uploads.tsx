// Uploads that pause and resume, and refuse an unsafe file with a reason.
//
// The backend is resumable: start, append at an offset, complete. Pausing keeps
// the offset, so resuming continues rather than restarting.
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { request } from "../lib/api";
import type { Upload } from "../lib/types";

type Row = {
  name: string;
  size: number;
  received: number;
  status: "queued" | "uploading" | "paused" | "done" | "failed";
  reason?: string;
  uploadId?: string;
  file?: File;
};

const BLOCKED = /\.(exe|dll|bat|cmd|sh|msi|scr)$/i;

export function UploadsScreen() {
  const queryClient = useQueryClient();
  const [rows, setRows] = useState<Row[]>([]);
  const [workspace, setWorkspace] = useState("workspace");
  const paused = useRef(false);

  const update = (name: string, patch: Partial<Row>) =>
    setRows((current) => current.map((row) => (row.name === name ? { ...row, ...patch } : row)));

  const push = async (file: File) => {
    if (BLOCKED.test(file.name)) {
      setRows((current) => [
        ...current,
        { name: file.name, size: file.size, received: 0, status: "failed", reason: "not a document type" },
      ]);
      return;
    }

    setRows((current) => [...current, { name: file.name, size: file.size, received: 0, status: "queued", file }]);

    try {
      const upload = await request<Upload>("/uploads", {
        method: "POST",
        body: { workspace, path: file.name, size: file.size },
      });
      update(file.name, { status: "uploading", uploadId: upload.id });
      await send(file, upload.id);
    } catch (error) {
      update(file.name, {
        status: "failed",
        reason: error instanceof Error ? error.message : "upload failed",
      });
    }
  };

  const send = async (file: File, uploadId: string) => {
    paused.current = false;
    const chunk = 256 * 1024;
    let offset = 0;
    while (offset < file.size) {
      if (paused.current) {
        update(file.name, { status: "paused" });
        return;
      }
      const slice = file.slice(offset, offset + chunk);
      await request(`/uploads/${uploadId}?offset=${offset}`, {
        method: "PUT",
        body: await slice.arrayBuffer(),
        headers: { "Content-Type": "application/octet-stream" },
      });
      offset += slice.size;
      update(file.name, { received: offset });
    }
    await request(`/uploads/${uploadId}/complete`, { method: "POST" });
    update(file.name, { status: "done" });
    // The upload is a job and the file now exists: refresh both lists.
    await queryClient.invalidateQueries({ queryKey: ["jobs"] });
    await queryClient.invalidateQueries({ queryKey: ["files"] });
  };

  return (
    <section className="uploads">
      <header className="page-head">
        <div>
          <h2 className="visually-hidden">Uploads and imports</h2>
          <p className="muted">Files on their way in. Pause, resume or cancel.</p>
        </div>
        <label className="field-inline">
          Workspace
          <input value={workspace} onChange={(event) => setWorkspace(event.target.value)} />
        </label>
      </header>

      <label className="dropzone">
        <span>Choose files</span>
        <input
          type="file"
          multiple
          className="visually-hidden"
          onChange={(event) => {
            for (const file of Array.from(event.target.files ?? [])) void push(file);
            event.target.value = "";
          }}
        />
      </label>

      {rows.length === 0 ? (
        <p className="muted">No files yet.</p>
      ) : (
        <ul className="upload-list">
          {rows.map((row) => (
            <li key={row.name} className="upload-row">
              <span className="upload-name">
                <span aria-hidden="true">📄</span> {row.name}
              </span>
              <span className="muted">
                {Math.round((row.received / Math.max(row.size, 1)) * 100)}% of {Math.round(row.size / 1024)} KB
              </span>
              <span className={`badge ${row.status === "failed" ? "badge-p1" : "badge-p3"}`}>
                <span aria-hidden="true">●</span> {row.status}
                {row.reason ? ` — ${row.reason}` : ""}
              </span>
              {row.status === "uploading" ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    paused.current = true;
                  }}
                >
                  Pause
                </button>
              ) : null}
              {row.status === "paused" && row.file && row.uploadId ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void send(row.file!, row.uploadId!)}
                >
                  Resume
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
