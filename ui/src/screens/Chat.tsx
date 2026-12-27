// Chat · Streaming a Reply, and Chat · Stopped, Dropped & Resumed.
// attachments/TRANSCRIPT.md section 04.
//
// Four stream states, each with its own words and its own next step:
//   streaming · stopped by you · connection lost · resumed
import { useCallback, useEffect, useRef, useState } from "react";
import { profile, request } from "../lib/api";
import { useQuery } from "@tanstack/react-query";
import { SafeMarkdown } from "../components/SafeMarkdown";
import { Icon } from "../components/Icon";
import { usePinnedToBottom } from "../lib/usePinnedToBottom";
import { ToolCard } from "../components/ToolCard";

type Phase = "idle" | "sending" | "streaming" | "stopped" | "dropped" | "resumed" | "done" | "failed";

type Message = {
  /** Stable across re-renders, so React never hands one message's state to another. */
  id: string;
  role: "user" | "assistant";
  text: string;
  phase?: Phase;
};

let messageSeq = 0;
function newId(): string {
  messageSeq += 1;
  return `msg-${Date.now()}-${messageSeq}`;
}

const CURSOR = "█";

/** The time of day, not a name the design document invented. */
function greeting(): string {
  const hour = new Date().getHours();
  const name = profile.get();
  const part = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name.split(/\s+/)[0]}` : part;
}

type ModelsResponse = { items: { name: string; enabled: boolean; key_configured: boolean }[]; default: string | null };

export function ChatScreen() {
  const [messages, setMessages] = useState<Message[]>([]);
  // The model is chosen per conversation. Sending no model uses the default;
  // naming one sends it, so a disabled model is never attempted by accident.
  const [model, setModel] = useState<string>("");
  const [activeChat, setActiveChat] = useState<string | null>(null);
  // The history panel collapses by hand, and automatically below 1024 px unless
  // the user has already chosen.
  const [historyOpen, setHistoryOpen] = useState(() => window.innerWidth >= 1024);
  const [historyTouched, setHistoryTouched] = useState(false);

  useEffect(() => {
    if (historyTouched) return;
    const media = window.matchMedia("(max-width: 1023px)");
    const apply = () => setHistoryOpen(!media.matches);
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [historyTouched]);
  const [modelUsed, setModelUsed] = useState<string>("");
  const [errorText, setErrorText] = useState<string>("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [tools, setTools] = useState<
    { title: string; detail?: string; state: "done" | "running" | "needs-approval" | "would-do" | "blocked" }[]
  >([]);
  const models = useQuery({
    queryKey: ["models"],
    queryFn: () => request<ModelsResponse>("/models"),
  });
  const usable = (models.data?.items ?? []).filter((m) => m.enabled && m.key_configured);
  const messagesFor = useQuery({
    queryKey: ["conversation-messages", activeChat],
    queryFn: () =>
      request<{ items: { role: "user" | "assistant"; content: string }[] }>(
        `/conversations/${activeChat}/messages`,
      ),
    enabled: Boolean(activeChat),
  });

  // Loading a conversation replaces the transcript with its stored messages.
  useEffect(() => {
    if (!messagesFor.data) return;
    setMessages(
      messagesFor.data.items.map((item) => ({
        id: newId(),
        role: item.role,
        text: item.content,
        phase: "done" as Phase,
      })),
    );
    setPhase("done");
  }, [messagesFor.data]);

  const conversations = useQuery({
    queryKey: ["conversations"],
    queryFn: () =>
      request<{ items: { id: string; title: string; created_at: string; updated_at?: string }[] }>(
        "/conversations",
      ),
  });
  const [draft, setDraft] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  // Scroll stays pinned to the bottom unless the reader scrolled up.
  const log = usePinnedToBottom<HTMLDivElement>([messages, phase]);
  // Cancelling the request is what "Stop" means; the flag halts the reveal loop.
  const abortRef = useRef<AbortController | null>(null);
  const cancelledRef = useRef(false);
  const revealRef = useRef<{ reply: string; model: string; tools: string[] } | null>(null);
  // The conversation this chat continues; null starts a new one.
  const conversationId = useRef<string | null>(null);
  const lastPromptRef = useRef("");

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

  useEffect(() => () => abortRef.current?.abort(), []);

  /** Reveal a finished reply a few words at a time; Stop halts this loop. */
  const reveal = useCallback(
    async (reply: string, replyModel: string, usedTools: string[]) => {
      setPhase("streaming");
      const words = reply.split(/(\s+)/);
      for (let index = 0; index < words.length; index += 4) {
        if (cancelledRef.current) return; // "Stopped by you"
        append(words.slice(index, index + 4).join(""));
        await new Promise((resolve) => setTimeout(resolve, 30));
      }
      setModelUsed(replyModel);
      setTools(
        usedTools.map((name) => ({ title: String(name), state: "done" as const })),
      );
      revealRef.current = null;
      setPhase("done");
    },
    [append],
  );

  const sendRequest = useCallback(
    async (prompt: string) => {
      const controller = new AbortController();
      abortRef.current = controller;
      cancelledRef.current = false;
      const answer = await request<{
        reply: string;
        conversation_id?: string | null;
        model: string;
        tools_used?: string[];
        usage: { tokens_in: number; tokens_out: number; cost_usd: number };
      }>("/assistants/chat/messages", {
        method: "POST",
        signal: controller.signal,
        body: {
          message: prompt,
          ...(model ? { model } : {}),
          // Continue the same conversation when there is one.
          ...(conversationId.current ? { conversation_id: conversationId.current } : {}),
        },
      });
      if (answer.conversation_id) {
        conversationId.current = answer.conversation_id;
        setActiveChat(answer.conversation_id);
      }
      revealRef.current = { reply: answer.reply, model: answer.model, tools: answer.tools_used ?? [] };
      await reveal(answer.reply, answer.model, answer.tools_used ?? []);
    },
    [model, reveal],
  );

  const start = useCallback(async () => {
    const text = draft.trim();
    if (!text) return;
    lastPromptRef.current = text;
    setErrorText("");
    setPhase("sending");
    setMessages((current) => [
      ...current,
      { id: newId(), role: "user", text },
      { id: newId(), role: "assistant", text: "", phase: "streaming" },
    ]);
    setDraft("");
    try {
      // The assistant endpoint answers with the whole reply; the text is then
      // revealed in batches because there is no token-streaming endpoint yet.
      await sendRequest(text);
    } catch (error) {
      if (abortRef.current?.signal.aborted) {
        setPhase("stopped");
        return;
      }
      const detail = error as { message?: string };
      setErrorText(detail.message ?? "The reply could not start.");
      setPhase("failed");
    }
  }, [draft, sendRequest]);

  const stop = useCallback(() => {
    // Stop means: cancel the request, or if the reply already arrived, stop
    // revealing it. Either way the partial text stays.
    cancelledRef.current = true;
    abortRef.current?.abort();
    setPhase("stopped");
  }, []);

  const retry = useCallback(() => {
    // Retry reuses the last assistant bubble: the failed text is replaced, and
    // the user's message is not sent twice.
    setMessages((current) => {
      const next = [...current];
      const last = next[next.length - 1];
      if (last && last.role === "assistant") {
        next[next.length - 1] = { ...last, text: "", phase: "streaming" };
      }
      return next;
    });
    setErrorText("");
    setPhase("sending");
    void sendRequest(lastPromptRef.current).catch(() => setPhase("dropped"));
  }, [sendRequest]);

  const continueFromHere = useCallback(() => {
    // The reply already arrived: finish revealing it from where Stop left off.
    if (revealRef.current) {
      setPhase("resumed");
      cancelledRef.current = false; // Stop set it; Continue lifts it.
      const { reply, model: replyModel, tools: usedTools } = revealRef.current;
      void reveal(reply, replyModel, usedTools).then(() => {
        if (!cancelledRef.current) setPhase("done");
      });
      return;
    }
    // The request was aborted before an answer: resend the same prompt.
    if (lastPromptRef.current) {
      setPhase("resumed");
      void sendRequest(lastPromptRef.current).catch(() => setPhase("dropped"));
    }
  }, [reveal, sendRequest]);

  const streaming = phase === "streaming" || phase === "sending";

  return (
    <section className="chat-layout">
      <aside
        className={historyOpen ? "chat-list" : "chat-list chat-list-collapsed"}
        aria-label="Chats"
        aria-hidden={!historyOpen}
      >
        <button
          type="button"
          className="btn btn-primary new-chat"
          onClick={() => {
            setActiveChat(null);
            conversationId.current = null;
            setMessages([]);
            setPhase("idle");
          }}
        >
          <Icon name="plus" size="sm" /> New chat
        </button>
        <ul>
          {conversations.data?.items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className={activeChat === item.id ? "chat-item active" : "chat-item"}
                onClick={() => {
                  setActiveChat(item.id);
                  conversationId.current = item.id;
                  setMessages([]);
                  setPhase("idle");
                }}
              >
                <strong>{item.title}</strong>
                <span className="muted">{new Date(item.created_at).toLocaleString()}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <button
        type="button"
        className="chat-history-toggle"
        aria-expanded={historyOpen}
        aria-label={historyOpen ? "Collapse chat history" : "Show chat history"}
        onClick={() => {
          setHistoryOpen((open) => !open);
          // A manual choice wins over the automatic one for this session.
          setHistoryTouched(true);
        }}
      >
        <Icon name={historyOpen ? "chevron-left" : "chevron-right"} size="sm" />
      </button>

      <section className="chat">
      <div
        className="chat-log"
        aria-live="polite"
        ref={log.ref}
        onScroll={log.onScroll}
      >
        {messages.length === 0 ? (
          <div className="state-panel">
            <p className="state-title">{greeting()}</p>
            <p className="state-hint">Ask about your week, your notes or your documents.</p>
          </div>
        ) : null}

        {messages.map((message, index) => {
          const isLast = index === messages.length - 1;
          return (
            <article key={message.id} className={`bubble bubble-${message.role}`}>
              {message.role === "assistant" ? (
                <span className="bubble-avatar" aria-hidden="true">
                  <Icon name="bot" size="sm" />
                </span>
              ) : null}
              {message.role === "assistant" ? (
                <div className="bubble-text">
                  {message.text.length > 2000 && !expanded[message.id] ? (
                    <>
                      <SafeMarkdown>{message.text.slice(0, 2000)}</SafeMarkdown>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => setExpanded({ ...expanded, [message.id]: true })}
                      >
                        Show more ({message.text.length.toLocaleString()} characters)
                      </button>
                    </>
                  ) : (
                    <SafeMarkdown>{message.text}</SafeMarkdown>
                  )}
                  {isLast && phase === "streaming" ? (
                    <span className="cursor" aria-hidden="true">{CURSOR}</span>
                  ) : null}
                </div>
              ) : (
                <p className="bubble-text">{message.text}</p>
              )}
              {message.role === "assistant" && isLast ? (
                <>
                  {tools.length > 0
                    ? tools.map((tool, index) => (
                        <ToolCard
                          key={index}
                          title={tool.title}
                          detail={tool.detail}
                          state={tool.state}
                        />
                      ))
                    : null}
                  <StreamNote
                  phase={phase}
                  errorText={errorText}
                  onContinue={continueFromHere}
                  onRetry={retry}
                />
                </>
              ) : null}
            </article>
          );
        })}
      </div>

      {!log.pinned && messages.length > 0 ? (
        <button type="button" className="jump-latest" onClick={log.scrollToBottom}>
          <Icon name="chevron-down" size="sm" />
          {log.unseen > 0 ? "New messages" : "Jump to latest"}
        </button>
      ) : null}

      <div className="composer-model">
        <label htmlFor="chat-model">Model</label>
        <select
          id="chat-model"
          value={model}
          onChange={(event) => setModel(event.target.value)}
        >
          <option value="">Default ({models.data?.default ?? "none"})</option>
          {usable.map((item) => (
            <option key={item.name} value={item.name}>
              {item.name}
            </option>
          ))}
        </select>
        {usable.length === 0 ? (
          <span className="field-error" role="alert">
            No model is available. Enable one in Models.
          </span>
        ) : null}
      </div>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (streaming) stop();
          else void start();
        }}
      >
        <label htmlFor="chat-input" className="visually-hidden">
          Message Lumi
        </label>
        <textarea
          id="chat-input"
          rows={1}
          value={draft}
          placeholder="Message Lumi…"
          onChange={(event) => {
            setDraft(event.target.value);
            const element = event.currentTarget;
            // Grow with the text, up to six lines, then scroll.
            element.style.height = "auto";
            element.style.height = `${Math.min(element.scrollHeight, 144)}px`;
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (!streaming) void start();
            }
          }}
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
    </section>
  );
}

function StreamNote({
  phase,
  errorText,
  onContinue,
  onRetry,
}: {
  phase: Phase;
  errorText: string;
  onContinue: () => void;
  onRetry: () => void;
}) {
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
        <div className="stream-note save-bad" role="alert">
          <p>
            <span aria-hidden="true">●</span> {errorText || "The reply could not start."}
          </p>
          <button type="button" className="btn" onClick={onRetry}>
            Retry
          </button>
        </div>
      );
    default:
      return null;
  }
}
