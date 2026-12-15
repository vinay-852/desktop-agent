# ADR-0005 - The LLM gateway and the first assistants

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M5

## Context

M5 introduces the first dependencies outside the standard library and the first code that can spend
money. Every model call has to go through one place that knows the price, retries failures, falls
back to another model or provider, records what happened, and never exposes a key. Assistants on top
of it have to converse with memory and change the user's data only through the services built in
M3.

## Decisions

1. **`langchain-core` + `langgraph`, not the full `langchain` package.** The core provides the
   message types, `BaseChatModel` and runnables; LangGraph provides the agent state machine. The
   meta-package would pull text splitters, community integrations and tracing clients the project
   does not use. The brief names LangChain and LangGraph, and these are their current core packages.
2. **One OpenAI-compatible `BaseChatModel` adapter instead of provider SDKs.** OpenAI, Groq,
   OpenRouter, Ollama, a local server and Google's compatible endpoint all speak the same
   `/chat/completions` shape. One adapter keeps the dependency surface small, makes the HTTP path
   testable against a local mock, and leaves room for a provider-specific adapter later.
3. **Models are rows; keys are environment variables.** The `models` table holds name, provider,
   model id, base URL, prices, context window, strength and enabled. Keys are read from
   `DA_<PROVIDER>_API_KEY` at call time, registered with the redaction layer, and never stored or
   returned; the API only reports whether one is configured.
4. **The gateway owns the chain.** A call resolves the requested or default model, then the user's
   fallback order. Each model is tried `llm_retries + 1` times with exponential backoff; a failure
   kind outside the configured set stops immediately. An unusable model (disabled, no key) is skipped
   with a recorded reason. When everything is exhausted, one `GatewayExhaustedError` lists every
   attempt.
5. **Every attempt is a row.** `llm_calls` records model, provider, attempt number, status, error
   kind, tokens, cost, duration and whether usage was estimated. The total and per-model breakdown
   come from those rows, so failed and abandoned attempts are visible rather than lost.
6. **Cost comes from provider usage, or an estimate that says so.** When the provider reports tokens
   the row is exact; otherwise characters are converted to tokens, `usage_estimated` is set, and the
   UI can say the figure is approximate.
7. **The default model is a runtime setting with a guarded change.** It lives in
   `runtime_settings`, so it survives a restart and can change without one. A change is refused for a
   disabled model or one without a key, and needs explicit confirmation when the new model is
   stronger or more than 1.5x the output price.
8. **Assistants are LangGraph state machines.** `think` asks the model, `act` runs one tool through
   the services, `respond` forces an answer when the step budget is spent. The graph is small enough
   to read and gives the loop a hard bound.
9. **A JSON protocol instead of provider tool calling.** The model returns
   `{"reply": ...}` or `{"action": ..., "args": {...}}`. Every provider behaves the same, fakes in
   tests need no tool-calling support, and an unknown action cannot do anything because tools are a
   fixed allow-list.
10. **Memory is two things.** Conversation history (last 30 messages) gives short-term continuity;
    the `memories` table holds facts the user asked to keep, and they are injected into the system
    prompt. Both live in SQLite, so a restart resumes the conversation.

## Alternatives considered

### Framework

| Option | Why not |
| --- | --- |
| Full `langchain` | Pulls integrations, text splitters and a tracing client the project does not use |
| `langchain-core` + `langgraph` | Chosen: messages, runnables and a graph runtime with the smallest dependency set that satisfies the brief |
| Raw `urllib` with no framework | Smallest, but the brief explicitly asks for LangChain and LangGraph, and the graph gives the agent loop a clean shape |
| Provider SDKs (openai, anthropic) | Two more dependencies, two more APIs to track, and keys spread across clients |

### Tool calling

| Option | Why not |
| --- | --- |
| Native tool calling per provider | Different shapes per provider, harder to fake, and a model that ignores the schema breaks the turn |
| LangChain `bind_tools` | Clean, but still provider-specific underneath and awkward to test without a live model |
| JSON protocol with a fixed tool allow-list | Chosen: uniform, testable, and safe by construction |

### Memory

| Option | Why not |
| --- | --- |
| Send the whole conversation | Unbounded cost and context; the last 30 messages plus memories is enough for a desktop assistant |
| Summarise old turns with another model | More calls and more cost for a benefit the brief does not require |
| History window + explicit memories | Chosen: cheap, predictable and durable |

## Consequences

**Positive**

- One place to change pricing, retries, fallback and keys; every caller benefits.
- The exhausted error is actionable: it names each model, kind and message.
- Costs are visible per attempt, including failures, so the monthly total is defensible.
- The assistants cannot exceed the tool allow-list or the service layer's rules.
- Tests are fast and deterministic: no live model, no internet, a local mock for the HTTP path.

**Negative**

- The runtime is no longer stdlib-only; `langchain-core`, `langgraph` and their transitive
  dependencies are now required. This is the explicit cost of the brief's framework requirement.
- The OpenAI-compatible adapter does not cover providers with a different API shape without a proxy
  or a new adapter.
- The JSON protocol depends on the model following instructions; a plain-text answer is accepted as
  the reply, but a malformed action is treated as text rather than repaired.
- Model output is not streamed; a long answer arrives at once.
- Token estimates for providers that omit usage can be off, which the `usage_estimated` flag admits.

## Follow-ups

- M6: document retrieval feeds the same gateway and the same cost ledger.
- M7: LangGraph assistants with longer-term memory build on this graph and the memory service.
- Later: token streaming through the M4 SSE feed, a provider-specific adapter where the compatible
  endpoint is not enough, and a budget cap that refuses calls above a monthly total.
