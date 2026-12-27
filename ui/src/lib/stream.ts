// One streaming client for everything the assistant does over time.
//
// fetch + ReadableStream rather than EventSource: the API needs a bearer header,
// and EventSource cannot send one. AbortController gives "stopped by you", and
// the last event id is resent so a reconnect resumes without repeating text.
//
// Shapes come from src/desktop_assistant/jobs/streams.py:
//   id: <n>\nevent: <name>\ndata: <json>\n\n

import { tokenStore } from "./api";

export type StreamEvent = {
  id: string | null;
  event: string;
  data: Record<string, unknown>;
};

export type StreamHandlers = {
  onEvent: (event: StreamEvent) => void;
  onError?: (error: Error) => void;
  onDone?: () => void;
};

export type StreamController = {
  stop: () => void;
  done: Promise<void>;
};

const TERMINAL = new Set(["job.done", "job.failed", "job.cancelled", "job.dead"]);

/** Parse an SSE frame into events. Exported so the parser is unit-testable. */
export function parseFrames(buffer: string): { events: StreamEvent[]; rest: string } {
  const events: StreamEvent[] = [];
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    if (!block.trim()) continue;
    let id: string | null = null;
    let name = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trim());
    }
    if (data.length === 0) continue;
    try {
      events.push({ id, event: name, data: JSON.parse(data.join("\n")) as Record<string, unknown> });
    } catch {
      /* a keepalive comment or a malformed frame is ignored, not fatal */
    }
  }
  return { events, rest };
}

export function openStream(
  url: string,
  handlers: StreamHandlers,
  { lastEventId }: { lastEventId?: string } = {},
): StreamController {
  const controller = new AbortController();
  const token = tokenStore.get();

  const done = (async () => {
    let buffer = "";
    let lastId = lastEventId ?? "";

    try {
      // A relative URL is the app's own API; an absolute one lets the tests
      // drive a real SSE server, which is the only way to hold a body open.
      const target = url.startsWith("http") ? url : `${window.location.origin}${url}`;
      const response = await fetch(target, {
        headers: {
          Accept: "text/event-stream",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...(lastId ? { "Last-Event-ID": lastId } : {}),
        },
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error(`stream failed with ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      for (;;) {
        const { value, done: finished } = await reader.read();
        if (finished) break;
        buffer += decoder.decode(value, { stream: true });
        const parsed = parseFrames(buffer);
        buffer = parsed.rest;
        for (const event of parsed.events) {
          if (event.id) lastId = event.id;
          handlers.onEvent(event);
          if (TERMINAL.has(event.event)) {
            controller.abort();
            handlers.onDone?.();
            return;
          }
        }
      }
      handlers.onDone?.();
    } catch (error) {
      // A deliberate stop is not a failure, and must not be retried.
      if (controller.signal.aborted) return;
      handlers.onError?.(error instanceof Error ? error : new Error(String(error)));
    }
  })();

  return { stop: () => controller.abort(), done };
}
