# UI M4 - Streaming, jobs and uploads: plan

**Scope.** M4 makes the app feel alive: a chat reply that arrives as it is written and can be
stopped, a stream that survives a dropped connection and resumes without repeating itself, a job
queue with progress and retries, reminders and a daily briefing, and uploads that pause, resume and
refuse unsafe files with a reason. It is the first milestone where the UI holds state that is
arriving rather than already arrived.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A stopped stream is treated as a failure and retried, so the reply restarts | Medium | High | An aborted `AbortController` short-circuits the retry loop; "stopped by you" is a distinct state from "connection lost", with different copy and different actions |
| The resumed stream repeats text the user already read | Medium | High | The client sends the last event id; if the backend does not support resume, the UI degrades to Retry plus "Continue from here" rather than pretending |
| Re-parsing the whole markdown document on every chunk blows the 50 ms budget | High | Medium | Buffer deltas and flush at most every 50 ms; memoise completed blocks and re-parse only the open block |
| Model output is rendered as HTML and becomes an injection path | Low | High | Render to React elements, never `innerHTML`; raw HTML stays disabled; a test feeds a hostile document and asserts nothing executes |
| A paused upload is resumed by re-sending the whole file, which looks like it worked | Medium | Medium | Resume requires a backend offset; without one the UI says "restart" honestly instead of showing false progress |
| Progress updates flood the screen reader | Medium | Medium | Announce at most once per second, and announce completion and failure only |
| The chat list re-renders the entire history on every token | Medium | Medium | Windowed rendering plus a per-message memo; measure with a 200-message conversation |

## Assumptions

1. Streaming is server-sent events over `fetch`, with `Authorization` and a POST body; the client is
   hand-written over an event-stream parser.
2. A reply has six states: streaming, stopped by user, connection lost, resumed, finished, failed.
3. Progress for jobs, imports and uploads uses one vocabulary: queued, running, paused, done,
   failed, stopped, resumed.
4. Polling is 2 s while work is running and 15 s otherwise, unless the live feed carries the update.
5. The composer swaps Send for Stop while streaming, and Enter sends while Shift+Enter adds a line.
6. A long message collapses behind "Show more" past a fixed length.
7. Uploads validate type and size before starting, and a refused file states the reason.
8. A missed reminder follows a visible rule (run late, merge, or drop) chosen per reminder.

## What the brief does not tell us

- **Does the backend support resume?** The design says "when the backend supports it"; if it does
  not, the resume state is unreachable and the UI must say so rather than fake it.
- **Is there one live feed or one per resource?** The design shows "one live progress feed"; M4
  builds one client that can subscribe to a resource, so either backend shape works.
- **What happens to a half-written reply when the tab is closed?** It is not persisted in M4; the
  message list reloads from the server, which decides whether it kept the partial text.
- **Are stopped replies kept in the history?** Yes, marked as stopped, with a Continue action.
- **How long is "Show more"?** The design shows a 4,812-character example collapsed; the threshold is
  a token constant, not a magic number in a component.

## Definition of done

- [ ] A reply streams into the transcript with a blinking cursor, and updates are batched at most
      every 50 ms.
- [ ] Stop ends the stream at once, marks the message stopped, and offers Continue.
- [ ] A simulated dropped connection shows the rose strip with Retry and Continue from here, and the
      half message is never presented as finished.
- [ ] A resumed reply repeats no text, and says so.
- [ ] Markdown renders headings, lists, tables, bold and code; raw HTML and unsafe links are
      removed, and a blocked link renders as a chip with an explanation.
- [ ] Code blocks render as text with a copy action and no run affordance.
- [ ] The job table shows priority, status, progress, tries and next-try, with Cancel and Retry, and
      a dead-list tab.
- [ ] Reminders show their missed-run rule and the daily briefing shows its late-run notice.
- [ ] Uploads show progress, can pause and resume (or honestly restart), and refuse a bad type with
      a reason.
- [ ] `prefers-reduced-motion` stops the cursor blink and the progress shimmer.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-success.svg` | Finished (imports, restore) |

## Result (implemented)

Built in `ui/src`: `lib/stream.ts`, `screens/Chat.tsx`, `screens/Jobs.tsx`,
`screens/Uploads.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | **122.00 kB gzip** (budget 350 kB) |
| `npx playwright test` | **83 passed** (M1–M4) |
| dev-only SSE fixture in `dist/` | absent, as intended |

### The four stream states

One `openStream` client serves chat, jobs and imports. It uses `fetch` +
`ReadableStream` rather than `EventSource`, because the API needs a bearer header
and `EventSource` cannot send one. `AbortController` gives "stopped by you", and the
last event id is resent so a resume does not repeat text. Updates are batched at
most every 50 ms, which is the design's streaming budget.

### How the stream states were tested, and why it took a fixture

Playwright's `page.route` fulfilment **always closes the body**, so a mocked stream
cannot stay open and the Stop state is unreachable. Two attempts failed for this
reason before it was clear. The fix is a dev-only Vite middleware that serves
`/sse-fixture/...` on the app's own origin: a real socket, so the client's real
read loop runs. A cross-origin fixture was tried first and correctly surfaced as
"Connection lost", which confirmed the client handles that case properly.

The fixture is `apply: "serve"`, so it never reaches a production build; a check
asserts that.

### Bugs and traps found

1. **A same-origin path was being rewritten** to `/api/v1/...`, so the fixture was
   unreachable. The client now uses an `/api/v1` path as given and any other URL
   unchanged.
2. **The "Send becomes Stop" test was passing for the wrong reason**: it held the
   request open with a promise and never asserted the streaming state was visible.
   Replaced with the real fixture.

### Not done

- Chat keeps no conversation history and does not send prior turns: the streaming
  transport is the milestone's subject, and `POST /api/v1/conversations` is not yet
  wired.
- Upload pause keeps the byte offset in memory only; a page reload loses it, because
  the backend's upload record is not re-read on mount.

## Out of scope for M4

Model selection and cost (M5). Knowledge indexing (M6). Run inspection (M7).
