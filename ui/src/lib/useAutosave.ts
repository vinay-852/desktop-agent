// Debounced autosave for one record, with the five write phases the design shows.
//
// The old autosave sent the version it was opened with on every write, so the
// second save of a session was always refused as a conflict. This hook keeps the
// server's latest version and body instead: every successful save adopts what the
// server answered, so the next save is based on it.
//
// Merging: the backend combines a stale edit with newer ones when they touch
// different lines (base_version), and answers merge_conflict when they overlap.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiFailure, request } from "./api";
import type { WriteState } from "./state";
import type { Note } from "./types";

export type Autosave = {
  state: WriteState<string>;
  /** Queue a change to the title and/or body; it is sent once typing pauses. */
  change: (patch: Patch) => void;
  /** Send now, for example when leaving the note. */
  flush: () => Promise<void>;
  /** After a conflict: overwrite with the user's text. */
  keepMine: () => Promise<void>;
  /** After a conflict: drop the user's text and take the server's. */
  useTheirs: () => void;
  retry: () => void;
};

export type Patch = { title?: string; body?: string };

type Options = {
  note: Note | null;
  delayMs?: number;
  /** Called with the server's note after each save, so the screen can refresh. */
  onSaved?: (note: Note) => void;
  /** Called when the server merged in changes the editor does not have yet. */
  onMerged?: (note: Note) => void;
};

export function useAutosave({ note, delayMs = 800, onSaved, onMerged }: Options): Autosave {
  const [state, setState] = useState<WriteState<string>>({ phase: "idle" });
  const server = useRef<{ id: string; version: number; title: string; body: string } | null>(null);
  const pending = useRef<Patch | null>(null);
  const timer = useRef<number | null>(null);
  const inFlight = useRef(false);

  // A different note starts from its own server state.
  useEffect(() => {
    server.current = note
      ? { id: note.id, version: note.version, title: note.title, body: note.body }
      : null;
    pending.current = null;
    if (timer.current) window.clearTimeout(timer.current);
    setState({ phase: "idle" });
  }, [note?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = useCallback(
    async (overwrite = false) => {
      const current = server.current;
      const wanted = pending.current;
      if (!current || wanted === null || inFlight.current) return;

      // Only what differs from the server is sent.
      const patch: Patch = {};
      if (wanted.title !== undefined && wanted.title !== current.title) patch.title = wanted.title;
      if (wanted.body !== undefined && wanted.body !== current.body) patch.body = wanted.body;
      if (Object.keys(patch).length === 0) {
        pending.current = null;
        return;
      }

      inFlight.current = true;
      setState({ phase: "saving", optimistic: patch.body ?? patch.title ?? "" });
      try {
        const saved = await request<Note>(`/notes/${current.id}`, {
          method: "PATCH",
          headers: { "Idempotency-Key": crypto.randomUUID() },
          // A body edit is merged against the version it started from. After a
          // conflict the user chose "keep mine", and a title-only change has no
          // text to merge, so those are written on top of the latest version.
          body:
            patch.body !== undefined && !overwrite
              ? { ...patch, base_version: current.version }
              : { ...patch, version: current.version },
        });
        // Adopt the server's answer, so the next save is based on it.
        server.current = { id: saved.id, version: saved.version, title: saved.title, body: saved.body };
        const stillCurrent =
          pending.current !== null &&
          pending.current.title === wanted.title &&
          pending.current.body === wanted.body;
        if (stillCurrent) pending.current = null;
        setState({ phase: "saved", at: new Date().toISOString(), version: saved.version });
        onSaved?.(saved);
        if (patch.body !== undefined && saved.body !== patch.body) onMerged?.(saved);
      } catch (error) {
        const failure = error as ApiFailure;
        if (failure.code === "merge_conflict" || failure.code === "version_conflict") {
          setState({
            phase: "conflict",
            mine: patch.body ?? patch.title ?? "",
            theirs: String(failure.details?.theirs ?? ""),
          });
        } else {
          setState({
            phase: "failed",
            error: { code: failure.code ?? "internal_error", message: failure.message },
            local: patch.body ?? patch.title ?? "",
          });
        }
      } finally {
        inFlight.current = false;
        // Typing continued while the write was in flight: send the newer text next.
        const next = pending.current;
        const base = server.current;
        if (
          next !== null &&
          base !== null &&
          ((next.body !== undefined && next.body !== base.body) ||
            (next.title !== undefined && next.title !== base.title))
        ) {
          timer.current = window.setTimeout(() => void send(), delayMs);
        }
      }
    },
    [delayMs, onMerged, onSaved],
  );

  const change = useCallback(
    (patch: Patch) => {
      pending.current = { ...pending.current, ...patch };
      if (timer.current) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void send(), delayMs);
    },
    [delayMs, send],
  );

  const flush = useCallback(async () => {
    if (timer.current) window.clearTimeout(timer.current);
    await send();
  }, [send]);

  const keepMine = useCallback(async () => {
    try {
      // Read the newest version, then write on top of it.
      const latest = await request<Note>(`/notes/${server.current?.id}`);
      if (server.current) server.current = { ...server.current, version: latest.version };
      await send(true);
    } catch (error) {
      const failure = error as ApiFailure;
      setState({
        phase: "failed",
        error: { code: failure.code ?? "internal_error", message: failure.message },
        local: pending.current?.body ?? pending.current?.title ?? "",
      });
    }
  }, [send]);

  const useTheirs = useCallback(() => {
    pending.current = null;
    setState({ phase: "idle" });
  }, []);

  const retry = useCallback(() => void send(), [send]);

  // Never lose text when the component goes away mid-edit.
  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current);
      if (pending.current !== null) void send();
    },
    [send],
  );

  return { state, change, flush, keepMine, useTheirs, retry };
}
