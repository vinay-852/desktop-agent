# M5 - LLM gateway and first agents: plan

**Scope.** Every model call goes through one gateway built on LangChain and LangGraph: a model
registry with prices, a configurable default, retries and fallback across models and providers, an
honest record of what every attempt cost, and four assistants that converse, remember and act on the
calendar and tasks through the existing services.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| An API key reaches a response, a log or the database | Medium | High | Keys are read from the environment at call time, registered for redaction, never stored in a row, never returned; a test greps every response and the run trace |
| A runaway agent spends the month's budget | Medium | High | A step budget per turn, per-attempt cost recorded, a total endpoint, and a confirmation step before switching to a pricier model |
| A provider outage takes the assistant down | Medium | High | Retries with backoff, a configurable fallback chain, and a distinct exhausted error that lists every attempt |
| A fallback loop hides a permanent misconfiguration | Low | Medium | Only configured failure kinds fall back; `invalid_request` stops immediately |
| The default model is changed to something unusable | Medium | Medium | The change is refused if the model is disabled or has no key, and needs confirmation when stronger or much more expensive |
| A tool call changes data the user did not intend | Medium | High | Tools run through the M3 services with the same validation, history and hooks; unknown tools are refused |
| Prompt injection through tool output | Medium | Medium | Tool results are data, not instructions; the system prompt says so, and the agent can only call the fixed tool list |
| Costs are guessed wrongly | Medium | Medium | Provider usage is used when present; otherwise an estimate is marked `usage_estimated` and the row says so |
| A model is asked to answer in JSON and does not | High | Low | The parser tolerates fences and prose; a plain answer is treated as the reply |

## Assumptions

1. The stack is `langchain-core` plus `langgraph`. The full `langchain` package is not needed; the core provides messages, `BaseChatModel` and runnables, and LangGraph provides the state machine.
2. Providers are reached through one OpenAI-compatible adapter, so OpenAI, Groq, OpenRouter, Ollama, a local server and Google's compatible endpoint all work; a provider without a compatible endpoint needs an explicit `base_url`.
3. Models live in SQLite (`models`) and are managed through the API or CLI. Prices are US dollars per million tokens, input and output separately.
4. API keys are environment variables named `DA_<PROVIDER>_API_KEY`, with `DA_LLM_API_KEY` as a fallback. They are never columns, never in the config file and never in a response.
5. The default model is a runtime setting, so it can change without a restart and survives one.
6. Retry count, retry delay, timeout and the set of failures that trigger a fallback are settings, not constants.
7. The fallback chain is the user's ordered list; each model is tried `llm_retries + 1` times before the next.
8. Cost is `tokens_in * input_price / 1e6 + tokens_out * output_price / 1e6`, per attempt, failed attempts included when the provider reported usage.
9. Assistants speak a small JSON protocol (`{"reply": ...}` or `{"action": ..., "args": {...}}`) rather than provider-specific tool calling, so every provider behaves the same and tests need no live model.
10. Tools are the fixed set in `assistants/tools.py`; they call the service layer, so history, validation, hooks and the workspace boundary all apply.
11. Conversation history (last 30 messages) and explicit memories live in SQLite, so a restart resumes the conversation.
12. Tests never call a live model: they inject fake `BaseChatModel`s and a local mock server for the HTTP adapter.

## What the brief does not tell us

- **Which model is "the default" if none is set?** Calls fail with a clear message rather than guessing; the user adds a model and chooses it.
- **Does a missing key trigger a fallback?** Yes: an unusable model is skipped with a recorded reason, so a second provider can still answer.
- **What counts as "notably stronger or more expensive"?** Stronger is a higher strength rating; more expensive is more than 1.5x the output price. Both produce a confirmation warning, never a silent switch.
- **How is a failed attempt billed?** As recorded: providers usually report no usage on a failure, so the row shows zero; if usage is present it is counted.
- **Should the assistant stream tokens?** The transport already streams job events; the gateway returns whole answers so fallback and cost accounting stay simple. Token streaming is a follow-up.
- **How much history is sent?** The last 30 messages plus memories; a long conversation is bounded rather than sent whole.
- **What happens when the step budget runs out?** A final call with tools removed asks for an answer, so the user always gets a reply.

## Definition of done

- [x] `uv run pytest` covers retries, fallback order, the exhausted error, non-fallback errors, disabled models, cost and totals, default-model checks and warnings, key redaction, assistant tool calls, memory and conversation persistence, and the HTTP adapter against a local mock server.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant models add ...` and `models list` show prices and key status.
- [x] `uv run desktop-assistant models default <name>` refuses a disabled or keyless model and warns before a costlier one.
- [x] `uv run desktop-assistant models costs` shows calls, tokens and the total.
- [x] `uv run desktop-assistant chat "hello"` answers through the gateway and prints the cost.
- [x] `POST /api/v1/assistants/calendar/messages` creates an event through the calendar service.
- [x] An exhausted gateway returns `502 llm_exhausted` with every attempt.
- [x] No response or run-trace file contains a provider key.
- [x] `git status --short` shows no database, no key and no data directory.

## Out of scope for M5

- Token-by-token streaming of model output through the API (the job feed exists; the gateway returns whole answers).
- Provider-specific tool calling and multimodal input.
- RAG over documents (M6) and multi-agent workflows (M9).
- Billing reconciliation with a provider.
