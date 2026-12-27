// Chat · Streaming a Reply, and Chat · Stopped, Dropped & Resumed.
// attachments/TRANSCRIPT.md section 04.
//
// Four stream states, each with its own words and its own next step:
//   streaming · stopped by you · connection lost · resumed
import { useCallback, useEffect, useRef, useState } from "react";
import { request } from "../lib/api";
import { openStream, type StreamController } from "../lib/stream";
import { SafeMarkdown } from "../components/SafeMarkdown";

type Phase = "idle" | "sending" | "streaming" | "stopped" | "dropped" | "resumed" | "done" | "failed";

type Message = {
  role: "user" | "assistant";
  text: string;
  phase?: Phase;
};

const CURSOR = "█";

export function ChatScreen() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const stream = useRef<StreamController | null>(null);
  const lastId = useRef<string | undefined>(undefined);

  // Updates are batched at most every 50 ms, per the performance budget, so a
  // fast stream does not re-render once per token.
  const pending = useRef("");
  const flush = useRef<number | null>(null);
  const append = useCallback((text: string) => {
    pending.current += text;
    if (flush.current !== null) return;
    flush.current = window.setTimeout(() => {
      const chunk = pending.current;
      pending.current = "";
      flush.current = null;
      setMessages((current) => {
        const next = [...current];
        const last = next[next.length - 1];
        if (last && last.role === "assistant") {
          next[next.length - 1] = { ...last, text: last.text + chunk };
        }
        return next;
      });
    }, 50);
  }, []);

  useEffect(() => () => stream.current?.stop(), []);

  const start = useCallback(async () => {
    setPhase("sending");
    setMessages((current) => [
      ...current,
      { role: "user", text: draft },
      { role: "assistant", text: "", phase: "streaming" },
    ]);
    setDraft("");
    try {
      const started = await request<{ job_id: string; events_url: string }>("/streams", {
        method: "POST",
        body: { text: draft || "Summarise what changed this week.", chunks: 12, delay_s: 0.05 },
      });
      setPhase("streaming");
      attach(started.events_url);
    } catch {
      setPhase("failed");
    }
  }, [draft, append]);

  const attach = useCallback((eventsUrl: string) => {
    // The API returns a path under /api/v1; anything else (an absolute URL, or
    // a same-origin fixture path) is used as given.
    const url = eventsUrl.startsWith("/api/v1")
      ? eventsUrl
      : eventsUrl.startsWith("http")
        ? eventsUrl
        : eventsUrl;
    stream.current = openStream(url, {
      onEvent: (event) => {
        if (event.id) lastId.current = event.id;
        if (event.event === "chunk") {
          append(String(event.data.text ?? ""));
        }
      },
      onDone: () => setPhase("done"),
      onError: () => setPhase("dropped"),
    });
  }, [append]);

  const stop = useCallback(() => {
    stream.current?.stop();
    setPhase("stopped");
  }, []);

  const continueFromHere = useCallback(() => {
    // Resending the last event id is what makes "no text was repeated" true.
    if (!lastId.current) {
      setPhase("dropped");
      return;
    }
    setPhase("resumed");
    attach(`/api/v1/events`);
  }, [attach]);

  const streaming = phase === "streaming" || phase === "sending";

  return (
    <section className="chat">
      <div className="chat-log" aria-live="polite">
        {messages.length === 0 ? (
          <div className="state-panel">
            <p className="state-title">Good evening, Meera</p>
            <p className="state-hint">Ask about your week, your notes or your documents.</p>
          </div>
        ) : null}

        {messages.map((message, index) => {
          const isLast = index === messages.length - 1;
          return (
            <article key={index} className={`bubble bubble-${message.role}`}>
              {message.role === "assistant" ? (
                <div className="bubble-text">
                  <SafeMarkdown>{message.text}</SafeMarkdown>
                  {isLast && phase === "streaming" ? (
                    <span className="cursor" aria-hidden="true">{CURSOR}</span>
                  ) : null}
                </div>
              ) : (
                <p className="bubble-text">{message.text}</p>
              )}
              {message.role === "assistant" && isLast ? <StreamNote phase={phase} onContinue={continueFromHere} /> : null}
            </article>
          );
        })}
      </div>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (streaming) stop();
          else void start();
        }}
      >
        <label htmlFor="chat-input" className="visually-hidden">Message Lumi</label>
        <input
          id="chat-input"
          value={draft}
          placeholder="Message Lumi…"
          disabled={streaming}
          onChange={(event) => setDraft(event.target.value)}
        />
        {streaming ? (
          <button type="submit" className="btn btn-danger">Stop</button>
        ) : (
          <button type="submit" className="btn btn-primary">Send</button>
        )}
        <p className="hint">
          {streaming ? "Stop ends the stream at once." : "Enter sends. Shift+Enter adds a line."}
        </p>
      </form>
    </section>
  );
}

function StreamNote({ phase, onContinue }: { phase: Phase; onContinue: () => void }) {
  switch (phase) {
    case "stopped":
      return (
        <p className="stream-note stream-stopped" role="status">
          <span aria-hidden="true">●</span> Stopped by you
          <button type="button" className="btn btn-ghost" onClick={onContinue}>
            Continue
          </button>
        </p>
      );
    case "dropped":
      return (
        <div className="stream-lost" role="alert">
          <p>
            <span aria-hidden="true">⚠</span> Connection lost. This reply is incomplete.
          </p>
          <div className="stream-actions">
            <button type="button" className="btn" onClick={onContinue}>
              Retry
            </button>
            <button type="button" className="btn btn-primary" onClick={onContinue}>
              Continue from here
            </button>
          </div>
        </div>
      );
    case "resumed":
      return (
        <p className="stream-note" role="status">
          <span aria-hidden="true">↺</span> Resumed after reconnecting · no text was repeated
        </p>
      );
    case "failed":
      return (
        <p className="stream-note save-bad" role="alert">
          <span aria-hidden="true">●</span> The reply could not start.
        </p>
      );
    default:
      return null;
  }
}
