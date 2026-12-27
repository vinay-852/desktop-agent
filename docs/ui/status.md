# UI status: what works, what does not, and why

Verified against the running backend at `127.0.0.1:8765` and the code, on 27 Dec 2026.
`attachments/TRANSCRIPT.md` is the design authority; `docs/ui/gaps.md` tracks it page by page.

---

## Part 1 — Verified working

Each line below was exercised, not assumed.

| Area | What was verified |
| --- | --- |
| Connect | Real `200` from `/health`; wrong token, unreachable backend and first run each have their own state |
| Chat with a model | A real Groq call returned `"hello from groq"` via `gpt-oss-20b`, with tokens and cost recorded |
| Chat stream states | streaming, stopped by you, connection lost, resumed — tested against a real SSE socket |
| Create task | Created "Send Alpha budget to Rohan" and saw it in the list |
| Edit task, complete, reopen | Wired to `PATCH`, `POST /complete`, `POST /reopen` |
| Models | List, prices, status, set default (with the warning that a disabled model cannot be chosen) |
| Cost | Real totals and per-message rows |
| Approvals | Dialog with Deny focused, expiry countdown, approve and reject |
| Audit | Chain verified against the real log |
| Privacy | Redaction view, export, erase guarded by the exact phrase |
| Memory | List, provenance ("why does Lumi know this?"), delete, conflict choice |
| Runs | List, detail, steps, resume, replay, branch, compare |
| Files | Browse after the workspace directory was created |
| Settings | Renders, validates at the field, explains where each value comes from |
| Shell | Icons, today's cost, count badges, light/dark/system with no flash |
| Workflow canvas | The three real graphs, links table, keyboard path, per-step problems |
| Accessibility | axe on every screen; 31 design quotes pinned and checked in CI |
| Layout | 68 checks: 17 screens × 4 widths, no collisions, no horizontal overflow |
| Budget | Initial bundle 118 kB gzip against 350; no external hosts |

---

## Part 2 — Broken or missing

### A. Bugs in code I wrote

| # | Problem | Cause | Where |
| --- | --- | --- | --- |
| A1 | **Previous conversations did not load** | Clicking a chat set an id but never fetched `/conversations/{id}/messages`. **Fixed** in this pass; needs a test. | `screens/Chat.tsx` |
| A2 | **Files card overflows its column** | `.folders` is a fixed 280 px, but the heading plus "Add folder" do not fit, so the heading wraps and the card grows past the grid track | `styles.css` `.folders` |
| A3 | **Uploads unreachable in practice** | Uploads renders as a section *below* the jobs table; nothing indicates it is there | `screens/Jobs.tsx` |
| A4 | **Notes Pinned/Trash tabs are inert** | Tabs render, but the `tab` state never reaches the query | `screens/Notes.tsx` |
| A5 | **Event editor unreachable** | Built and typechecked, but no "New event" button opens it | `screens/Calendar.tsx` |
| A6 | **Only the first contradiction showed** | `items[0]` hard-coded. **Fixed** in this pass; needs a test. | `screens/Knowledge.tsx` |
| A7 | **Tasks sort is sent but ignored** | The backend has no `sort` parameter; the UI offers one | `screens/Tasks.tsx` |
| A8 | **Settings Save changes writes nothing** | No settings write endpoint exists; the button now says so instead of pretending | `screens/Settings.tsx` |

### B. Built but no way to reach the action

| # | Missing | What exists on the backend |
| --- | --- | --- |
| B1 | **Add a knowledge folder** — **fixed** in this pass (a folder field plus "Add to index") | `POST /index/scan {workspace, path}` |
| B2 | **Start a workflow** — no button anywhere runs `meeting`, `presentation` or `email` | `POST /workflows/{kind}/runs` |
| B3 | **Reminders and daily briefing** — no screen | `POST /schedules`, `GET /briefing` |
| B4 | **Meeting notes** — no screen | `GET /meetings/trends` only; no per-meeting transcript endpoint |
| B5 | **Uploads to a chosen workspace** — the workspace is a free-text field with no validation | `POST /uploads` |

### C. Backend has no endpoint — the UI cannot be built

| # | Feature | Status |
| --- | --- | --- |
| C1 | **Rules editor** (who / action / where / decision) | No `/rules` or `/policy` endpoint. The policy reads settings only. |
| C2 | **Authoring a workflow** | No definition endpoint. Three graphs are fixed in `workflows/graphs.py`. The canvas is honestly a viewer. |
| C3 | **Saving settings from the UI** | Settings come from env and TOML; nothing writes back |
| C4 | **Enabling/disabling an assistant** | The catalogue is static; the switch is local state only |
| C5 | **Plug-ins and MCP tools** | No backend surface at all |

### D. Visual gaps against the design pages

| # | Gap | Design page |
| --- | --- | --- |
| D1 | Side panels **stack** below 1280 px instead of becoming drawers | Type, Spacing, Radius & Layout |
| D2 | **No toast is ever fired** — sonner is wired but unused | Molecules · Feedback |
| D3 | **Button loading states** (spinner + label) missing | Atoms |
| D4 | **No pagination control**; lists show a count only | Tasks, Molecules |
| D5 | **Calendar has no now line and no multi-day spanning** | Calendar · Week View |
| D6 | **Run timeline does not bracket parallel steps side by side** | Runs · Timeline |
| D7 | **Sparkline** chart type missing | Organism · Charts |
| D8 | Month view shows one week, not a month | Calendar · Month |
| D9 | Notes history shows the latest previous version, not a chosen one; no restore | Notes · History |
| D10 | Tool cards exist but are only populated from `tools_used`; no approval or blocked states appear in practice | Chat Building Blocks |

---

## Part 3 — Root causes

| Pattern | Instances | Fix shape |
| --- | --- | --- |
| Read path built, write path skipped | A8, B1, B2 | Add the action, or say plainly that it needs the backend |
| Built but not connected to a trigger | A5, A3, A6 | A button, a tab, or a list |
| Rendered but inert | A4, A7 | Wire state into the query |
| Layout defect | A2, D1 | CSS |
| No backend endpoint | C1–C5 | Needs a decision: add the endpoint, or drop the feature from scope |

The `tests/inert.spec.ts` audit finds the third class automatically. It currently reports buttons
with no effect on Chat, Tasks, Files, Workflows and Assistants — those reports are the next batch of
A4/A7-style bugs.

---

## Part 4 — Suggested order

1. **A2** Files overflow, **A3** Uploads as a tab — visual, quick, high visibility
2. **A4, A5, A6, A7** wire the inert controls; add tests for each
3. **B2** Start a workflow — a small form, unlocks a feature that already works underneath
4. **B3** Reminders — `POST /schedules` is ready
5. **D2, D3, D4** feedback, loading states, pagination — design-system completeness
6. **C1, C2** need a decision: add `/rules` and workflow authoring to the backend, or declare them
   out of scope and remove the canvas's builder affordances
7. **B4** meeting notes needs a backend endpoint for a single meeting

---

## Part 5 — Tests that should exist and do not

| Missing test | Why it matters |
| --- | --- |
| Conversation switching loads messages | A1 shipped broken; nothing would have caught it |
| Adding a knowledge folder queues a job | B1 |
| Every tab changes the result set | A4 |
| The event editor opens from the calendar | A5 |
| The workflow can be started from the UI | B2 |
| No element exceeds its grid track | A2, D1 |

---

## Part 6 — Defects found from the running UI (27 Dec, second pass)

Each was found by looking at a screen, not by reading the plan. All are now fixed and verified,
except where marked.

| # | Defect | Class | State |
| --- | --- | --- | --- |
| 6.1 | **Scope tabs on the entry point did nothing** — Personal/Calendar/Tasks changed the chip and nothing else | Rendered but inert | Fixed: scope narrows which assistants may answer |
| 6.2 | **Assistant on/off switches did nothing** — the assistant stayed in routing | Rendered but inert | Fixed: switched-off assistants are excluded; the screen says the setting is per session because the catalogue is fixed by the backend |
| 6.3 | **Presentation was a hardcoded sample** — the same slide for every user | Hardcoded data | Fixed: a topic field runs `POST /workflows/presentation/runs` and polls the run for its HTML |
| 6.4 | **No bot avatar on assistant messages** | Visual, per design | Fixed: every assistant bubble carries the bot icon |
| 6.5 | **No way to collapse the sidebar** | Missing affordance | Fixed: a toggle in the rail header, 218 → 64 px |
| 6.6 | **No logout or disconnect** | Missing affordance | Fixed: Disconnect clears the token and returns to Connect. The machine's `connected` state was `final`, so the event had nowhere to go — it now transitions back to `idle` |
| 6.7 | **Files card overflowed its column** | Layout | Fixed: the track is `minmax(240px, 320px)` and the heading no longer wraps |
| 6.8 | **Privacy showed invented personal data** ("Ahmed Khan", a real-looking email and phone) as if it were the user's | Hardcoded data | Fixed: labelled as an example, with a note that the real substitution happens in the backend |
| 6.9 | **The greeting and the profile name were from the design document** ("Meera", "Meera Iyer") | Hardcoded data | Fixed: the greeting follows the clock; the footer reads "Local profile · This computer only" |
| 6.10 | **Previous conversations did not load** | Read path only | Fixed: selecting a chat fetches its messages |

### The classes these belong to

| Class | Test that catches it | Exists? |
| --- | --- | --- |
| Rendered but inert | `tests/inert.spec.ts` clicks every button and fingerprints the page | Yes, but it only sees buttons — **tabs, switches and selects are not covered** |
| Hardcoded sample data | Nothing | **No test.** Should grep the source for design-document names |
| Missing affordance (collapse, logout) | Nothing | **No test.** Needs a checklist of expected controls per shell region |
| Layout overflow | `tests/layout.spec.ts` | Yes, at 4 widths |

### Still open after this pass

| # | Item | Blocked on |
| --- | --- | --- |
| 1 | Rules editor | Backend: no `/rules` or `/policy` endpoint |
| 2 | Authoring a workflow | Backend: no definition endpoint; three graphs are fixed |
| 3 | Saving settings | Backend: no settings write endpoint |
| 4 | Persisting assistant on/off | Backend: the catalogue is static |
| 5 | Meeting notes screen | Backend: no per-meeting transcript endpoint |
| 6 | Plug-ins and MCP tools | Backend: no surface at all |
| 7 | Uploads to a chosen workspace | Needs workspace validation in the form |
| 8 | Reminders and briefing UI | `POST /schedules` exists; the screen does not |
| 9 | Notes Pinned/Trash tabs | Needs wiring to the query |
| 10 | "New event" to reach the event editor | Needs a button on the calendar |
| 11 | Tasks sort | The backend has no `sort` parameter; the UI offers one |
| 12 | Calendar now line, multi-day spanning, real month view | Not built |
| 13 | Parallel step bracketing in the run timeline | Not built |
| 14 | Toasts never fired, no button loading states, no pagination control | Not built |
| 15 | Side panels do not become drawers below 1280 px | Not built |

### The three tests that would have caught this pass's bugs

1. **Every interactive control changes something** — extend `inert.spec.ts` from buttons to tabs,
   switches and selects.
2. **No design-document sample data in source** — a grep for "Meera", "Ahmed", "Alpha steering",
   "hello.example" in `src/`.
3. **The shell has the controls it promises** — collapse, disconnect, theme, cost, status.
