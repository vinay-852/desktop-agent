// Entry Point · Routing to the Right Assistant, and Assistants · Your Own,
// Plug-ins & Outside Tools. attachments/TRANSCRIPT.md section 09.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "../lib/api";
import { ReadStateView } from "../components/states/ReadStateView";
import { SafeMarkdown } from "../components/SafeMarkdown";
import { SourceChip } from "../components/SourceChip";
import { route, type RoutedAssistant } from "../lib/routing";
import { SandboxedFrame, downloadHtml } from "../components/SandboxedFrame";
import type { AssistantInfo, AssistantReply, Source } from "../lib/types";

const SCOPES = ["General", "Personal", "Calendar", "Tasks"] as const;

export function EntryPointScreen() {
  const [scope, setScope] = useState<(typeof SCOPES)[number]>("General");
  const [message, setMessage] = useState("");
  const [routed, setRouted] = useState<RoutedAssistant[] | null>(null);
  const [reply, setReply] = useState<AssistantReply | null>(null);
  const [sending, setSending] = useState(false);
  const [noMatch, setNoMatch] = useState(false);

  const catalogue = useQuery({
    queryKey: ["assistants"],
    queryFn: () => request<{ items: AssistantInfo[] }>("/assistants"),
  });

  const ask = async () => {
    if (!message.trim() || !catalogue.data) return;
    setReply(null);
    setNoMatch(false);
    const chosen = route(message, catalogue.data.items);
    setRouted(chosen);
    setSending(true);
    try {
      const first = chosen[0]!;
      const answer = await request<AssistantReply>(
        `/assistants/${first.assistant.name}/messages`,
        { method: "POST", body: { message, dry_run: false } },
      );
      setReply(answer);
    } catch {
      setNoMatch(true);
    } finally {
      setSending(false);
    }
  };

  const data = catalogue.data;
  const state = catalogue.isPending || !data
    ? catalogue.isError
      ? ({ status: "error", error: { code: "error", message: "Could not load assistants." } } as const)
      : ({ status: "loading" } as const)
    : data.items.length === 0
      ? ({ status: "empty" } as const)
      : ({ status: "ready", data } as const as { status: "ready"; data: { items: AssistantInfo[] } });

  return (
    <section className="entry">
      <header className="page-head">
        <div>
          <h2>One place to ask</h2>
          <p className="muted">Lumi works out which assistant should help, and says why.</p>
        </div>
      </header>

      <div className="segmented" role="radiogroup" aria-label="Scope">
        {SCOPES.map((value) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={scope === value}
            className={scope === value ? "segmented-item active" : "segmented-item"}
            onClick={() => setScope(value)}
          >
            {value}
          </button>
        ))}
      </div>

      <div className="ask-row">
        <label htmlFor="entry-message" className="visually-hidden">Ask anything</label>
        <input
          id="entry-message"
          value={message}
          placeholder="Ask anything…"
          onChange={(event) => setMessage(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") void ask();
          }}
        />
        <button type="button" className="btn btn-primary" onClick={() => void ask()} disabled={sending}>
          {sending ? "Asking…" : "Send"}
        </button>
      </div>

      {routed ? (
        <div className="routing-card">
          <p>
            <strong>
              Sent to {routed.length} assistant{routed.length === 1 ? "" : "s"}
            </strong>
          </p>
          <ul>
            {routed.map((item) => (
              <li key={item.assistant.name}>
                <strong>{item.assistant.name}</strong> — <span className="muted">{item.reason}</span>
              </li>
            ))}
          </ul>
          <p className="hint">
            Wrong choice?{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                setRouted(null);
                setReply(null);
              }}
            >
              Send to a different assistant
            </button>{" "}
            — Lumi learns from this.
          </p>
        </div>
      ) : null}

      {noMatch ? (
        <div className="state-panel">
          <p className="state-title">No assistant fits this request</p>
          <p className="state-hint">That needs a tool Lumi does not have yet.</p>
          <div className="state-action">
            <button type="button" className="btn">Create an assistant</button>
            <button type="button" className="btn">Add a tool</button>
          </div>
        </div>
      ) : null}

      {reply ? (
        <div className="answer card">
          <SafeMarkdown>{reply.reply}</SafeMarkdown>
          {Array.isArray(reply.sources) && reply.sources.length > 0 ? (
            <p className="answer-sources">
              Sources:{" "}
              {(reply.sources as Source[]).map((source, index) => (
                <SourceChip key={index} index={index + 1} source={source} />
              ))}
            </p>
          ) : null}
          <p className="muted">
            {reply.model} · {reply.usage.tokens_in + reply.usage.tokens_out} tokens · $
            {reply.usage.cost_usd.toFixed(4)}
          </p>
        </div>
      ) : null}

      <section className="presentation card">
        <h3>Presentation</h3>
        <p className="muted">
          Generated pages render in an isolated frame: they cannot read Lumi's data or open other
          pages.
        </p>
        <SandboxedFrame
          title="Presentation preview"
          html={`<!doctype html><html><head><title>Slide</title></head><body style="font-family:system-ui;margin:0;padding:24px"><p style="letter-spacing:.2em;color:#52606d;font-size:12px">ALPHA · STEERING</p><h1 style="font-size:28px;margin:8px 0">Cutover on Saturday night</h1><ul style="line-height:1.8"><li>Window 22:00–02:00 IST</li><li>Rollback reopens writes</li><li>Hello informed by Friday</li></ul></body></html>`}
        />
        <div className="editor-actions">
          <button
            type="button"
            className="btn"
            onClick={() =>
              downloadHtml("<html><body><h1>Cutover on Saturday night</h1></body></html>", "alpha-steering.html")
            }
          >
            Download HTML file
          </button>
        </div>
      </section>

      <section className="assistants">
        <h3>Assistants, plug-ins &amp; tools</h3>
        <ReadStateView
          state={state}
          errorTitle="Could not load assistants"
          onRetry={() => void catalogue.refetch()}
          empty={{ title: "No assistants yet" }}
        >
          {(page) => (
            <ul className="assistant-list">
              {page.items.map((assistant) => (
                <AssistantRow key={assistant.name} assistant={assistant} />
              ))}
            </ul>
          )}
        </ReadStateView>
      </section>
    </section>
  );
}

function AssistantRow({ assistant }: { assistant: AssistantInfo }) {
  const [on, setOn] = useState(true);
  return (
    <li className="assistant-row">
      <span>
        <strong>{assistant.name}</strong>
        <span className="muted"> — {assistant.description}</span>
      </span>
      <span className="badge badge-p3">
        <span aria-hidden="true">●</span> {on ? "On" : "Off"}
      </span>
      <label className="switch">
        <input
          type="checkbox"
          role="switch"
          checked={on}
          aria-label={`${assistant.name} enabled`}
          onChange={(event) => setOn(event.target.checked)}
        />
        <span>{on ? "On" : "Off"}</span>
      </label>
    </li>
  );
}
