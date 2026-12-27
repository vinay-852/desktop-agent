# Plan: make the UI match the design document

Source: the 34 screen photos of `Lumi_UI_Design_Document_v1.0.pdf` pasted on 27 Dec 2026, plus
`attachments/TRANSCRIPT.md`. Status as of the same day. This replaces the open items in
`status.md` and `gaps.md`.

---

## 1. How to close the gap efficiently (research summary)

| Finding | Source | What we do with it |
| --- | --- | --- |
| Judging a render by eye plateaus at "looks right"; an objective pixel diff against the target gives a ranked worklist and a stop condition. | mirlohi.com "Seeing isn't measuring"; Playwright docs | Every screen gets a **visual gate**: Playwright `toHaveScreenshot()` against a baseline cut from the design page, with `maxDiffPixelRatio`. Work stops per screen when it passes, not when it "looks fine". |
| Phone photos of a monitor are skewed and unevenly lit, so they cannot be pixel baselines. | own check of the 34 photos | **Export the PDF pages to PNG** (`pdftoppm -r 110`) and crop the app frame from each. Needs the PDF file itself; the photos stay as the reference until then. |
| React Aria Components is the accessible headless kit with date pickers, tables, tabs, dialogs, selects and a virtualizer; Radix/Base UI lack date pickers and tables. | dbggr.dev, themes.dev comparisons (2026) | Keep **React Aria** (already installed, now used for Notes tabs) as the one component layer. No second kit. |
| Proven React Flow builders use Zustand + `zundo` for undo/redo, a node palette, an inspector panel, live graph validation (one start, an end, no orphans, no cycles) and a dry-run simulator. | akzarma/flow-builder, NexusFlow, stepflow-builder | The **workflow builder** follows that layout and those libraries. |
| User-defined workflows are stored as JSON and compiled to a LangGraph `StateGraph` at run time, against a registry of trusted node types; no executable code in the definition. | AIAgentOrchestrationPlatform, dynamic-langgraph, langgraph-exec, Forge compiler | The backend gets **workflow definitions + versions + a compiler** from JSON to LangGraph, using node types we register (assistant, condition, loop, variable, sub-workflow, approval, end). |
| Recharts `ComposedChart` draws a forecast band as a range `Area` behind a dashed projected `Line`. | Recharts banded-chart example; shadcn range block | **Recharts** replaces the hand-drawn SVG charts (cost per day, forecast band, retrieval quality, run trends, judge scores). |

Principle for the rest: **one library per concern, the backend decides, the screen never invents data.**

## 2. Library per concern

| Concern | Library | Status |
| --- | --- | --- |
| Calendar grid, views, drag | FullCalendar 6 | done (week/month/day/list, now line) |
| Rich text notes | TipTap 3 + `@tiptap/markdown` | done |
| Date phrases / repeats | chrono-node + rrule | done |
| Forms and validation | react-hook-form + zod | event editor done; tasks, models, rules, settings, reminders to do |
| Tabs, selects, date/time pickers, dialogs, switches, tooltips | react-aria-components | tabs done; rest to do |
| Tables: sort, paginate, select rows | @tanstack/react-table | installed, not used yet |
| Long lists (audit, jobs, notes) | @tanstack/react-virtual | installed, not used yet |
| Charts | recharts | **add** |
| Workflow canvas | @xyflow/react + zustand + zundo | xyflow installed; **add zustand, zundo** |
| Auto layout of graphs | @dagrejs/dagre | installed, not used yet |
| Toasts | sonner | wired, now used in Notes |
| Icons | lucide-react (all) + vendored set | added |
| Diff | diff | done |
| Markdown output | react-markdown + rehype-sanitize | done |
| Visual gate | Playwright `toHaveScreenshot` | **add** |

## 3. Corrections that apply to every screen

These come from comparing the photos as a set; doing them once fixes most screens.

1. **The page heading is visible.** Every design page shows the small title in the top bar *and* a
   large heading with a subtitle in the content ("Jobs / Background work, retries and limits"). I
   hid the content heading earlier; that was wrong. Restore it as a shared `PageHeader`
   (title, subtitle, actions on the right).
2. **Top bar:** search pill with `Ctrl K`, status pill **"Connected · 127.0.0.1:8765"** (address
   included), and today's cost. Address is missing today.
3. **Rail:** icon + label, red count badges on Jobs and Approvals, Documents/Knowledge under Files,
   profile at the bottom. Done except the order and the badge colour.
4. **Cards and tables:** 16 px card radius, uppercase muted table headers, status as a coloured
   dot + word badge, row actions as icon buttons on the right.
5. **Stat cards** (Jobs, Cost, Forecast, Knowledge): one shared `StatCard` with label, value,
   sub-line.
6. **Sample names stay out.** The design uses Meera, Rohan, Alpha; the app shows the user's data or
   a real empty state.

## 4. Phases

### Phase 0. Stabilise what is in flight (first)

- [ ] Chat **Stop** really cancels: abort the request and the reveal loop; Continue reveals the rest;
      Retry resends without duplicating the user message. Remove the dead demo-stream code.
- [ ] Fix the 30 failing UI tests: most target the old Calendar and Notes DOM, the old chat demo
      stream and the hidden headings.
- [ ] Commit: backend migration 9 (pinned notes, trash listing, `query_one` fix, hooks race fix),
      library-based Calendar, Notes, event editor, phrase parser, native tool-call recovery.

### Phase 1. Shared kit (makes every later screen faster)

`PageHeader`, `StatCard`, `DataTable` (TanStack Table: sort, paginate, empty/loading/error rows,
row selection), `Badge`, `Banner` (teal / amber / red / purple dry-run), `Dialog` and `ConfirmDialog`
(React Aria), `Select`, `DatePicker`, `TimeField`, `Switch`, `SegmentedControl`, `FilterBar`,
`KeyValue`, `Chart` wrappers (line, line-with-band, bar-with-range, sparkline), `EmptyState` with
illustration. Plus the visual-gate harness.

### Phase 2. Screens, in this order

Legend: **UI** = frontend only · **BE** = needs a backend change first.

| # | Screen (design page) | What the design shows that we lack | Work | Needs |
| --- | --- | --- | --- | --- |
| 1 | App shell & banners | address in status pill; banner variants with actions (unreachable, token rejected, key missing, dry run, out of date); welcome chips | PageHeader, banners, chips | UI |
| 2 | Settings | value / "comes from" / "applies" table with revert per row; Connection test; Appearance; "Which value wins" | table + forms | **BE** settings write endpoint |
| 3 | Tasks list & editor | search, Open/Due today/Done chips, Project and Sort selects, checkbox column, project tag, due, priority dot, "1–6 of 143 · sorted by due date" pager; editor with due date picker, project, priority, notes limit, "Version 7 · saved 4 s ago" | DataTable + RHF/zod + DatePicker | **BE** `q`, `project`, `due`, `sort`, total count on `/tasks` |
| 4 | Notes search & editor | done: tabs with counts, highlighted matches, editor, pin, trash. Lacking: tags, "History (7)" count | tags | **BE** note tags (or drop) |
| 5 | Notes history | full view: version list with author ("You", "Lumi · cleaned up headings"), compare vX → vY selectors, "+5 added −2 removed", Restore, Back | upgrade inline panel to full view | UI (actor is in history) |
| 6 | List states | stale "Out of date. Changed elsewhere. Refresh" | listen to `/events` and mark stale | UI |
| 7 | Conflicts, retries & trash | conflict dialog: yours vs elsewhere, combined result, Keep mine / Take theirs / **Combine**; trash list with "removed after 30 days" | dialog | **BE** merge details in the 409 body (check first) |
| 8 | Calendar week / month / zones | custom header (Week of…, zone pill, Day/Week/Month, ‹ Today ›); multi-day bar; side-by-side clash; colour per event | restyle FullCalendar header, event colours | UI |
| 9 | Event editor | Start/End pickers, time-zone select with "also shown as…", Repeat and Ends selects, clash warning, "Edit repeating event" dialog (only this / this and following / all), exceptions list with Undo | rebuild with React Aria pickers | **BE** "this and following" split (check), clash preview |
| 10 | Files | breadcrumb with "Allowed", folder rows with access mode and date, remove-folder icon | small | **BE** add/remove workspace at runtime |
| 11 | Chat streaming | conversation list, assistant card with lists, live tool card ("Creating 2 of 3"), meta "Personal assistant · 214 tokens · $0.002", attach button | meta line, tool cards from real results | **BE** streamed replies (SSE) for true token streaming and live tool progress |
| 12 | Chat stopped / dropped / resumed | Stopped by you + Continue; connection lost + Retry / Continue from here; resumed | Phase 0 fix; resumed needs streaming | BE (same as 11) |
| 13 | Jobs | stat cards, tabs incl. Dead list, table with progress bar and tries, "Next try in 40 s", Pause new jobs | DataTable + tabs | UI |
| 14 | Reminders, briefing & uploads | reminders with missed-run policy, New reminder; daily briefing card; upload card with drop zone, pause/resume, safety refusal | three cards | UI (`/schedules`, `/briefing`, `/uploads` exist) |
| 15 | Assistants: actions, safe text, cost | scope chips above chat, action cards ("Moved … Done · View event"), blocked link chip, meta with Copy and cost detail | chips + action cards | **BE** structured action results in the reply (today only tool names) |
| 16 | Models | Add model / Refresh, role badges, fallback order card, "Cannot make X the default" dialog with what was checked | dialog + forms | **BE** fallback order write |
| 17 | Usage & cost | Today / Week / Month-of-budget / Failed tries cards; cost per day chart; messages with attempts; "None of the models could answer" banner | Recharts | UI (aggregate `/llm/calls` by day) |
| 18 | Knowledge: indexing | indexed folders with Up to date / Indexing N files / Needs repair, Repair, Add folder, last run, could-not-read list, interrupted banner | cards | UI (`/index`, `/index/repair` exist) |
| 19 | Knowledge: contradictions & quality | side-by-side sources with highlighted values, Mark A / Mark B / Ignore, quality chart, question set with Found Yes/No, Run my question set | Recharts + list | **BE** mark-as-correct (only dismiss exists) |
| 20 | Meeting notes | meeting list, summary, decisions and actions ("Added to Tasks"), who said what, trend chart, run again | read meeting workflow runs | UI (check run result shape) |
| 21 | Runs: timeline | parallel steps bracketed side by side, step detail panel with error and input, Resume / Replay / Branch | layout | **BE** parallel group id on steps |
| 22 | Runs: compare replays | two result cards with changed lines, time/cost deltas, per-step Same/Changed/New table, Keep replay | table + diff | UI (`/compare` exists) |
| 23 | Memory | usage count per fact ("used 6 times"), edit, delete, needs your choice, dropped, search, Clean up | edit inline | **BE** usage count |
| 24 | Safety: approval & dry run | approval dialog with recipients, rule that asked, risk, expiry; dry-run "What Lumi would do" list with Run it for real | dialog | **BE** rule id + risk + recipients on approvals |
| 25 | Safety: rules | rules table (who / action / where / decision), editor with field errors, Test this rule, spend limit | full screen | **BE** rules CRUD + test endpoint |
| 26 | Safety: audit | Verify log + Export, search, Who / Decision / date filters, rule column, infinite list | DataTable + virtual | **BE** filters on `/audit` |
| 27 | Safety: privacy, alerts, export, erase | done mostly; alerts list with Review; erase dialog with counts | dialog | UI |
| 28 | Entry point | "Sent to 2 assistants" with reasons, Why?, Send to a different assistant, no-fit card | restyle | UI |
| 29 | Assistants, plug-ins & tools | your assistants with permissions, plug-ins, MCP servers with toggles, New assistant, Add plug-in, Connect | full screen | **BE** custom assistants, plug-ins, MCP registry |
| 30 | Workflow builder | see Phase 3 | | **BE** |
| 31 | Workflow versions, triggers & history | see Phase 3 | | **BE** |
| 32 | Cost forecast & what-if | four stat cards, daily cost with dashed forecast and band, budget line, slider "8 of 10 outcomes", find a run by id | Recharts | UI (budget stored locally until BE) |
| 33 | Quality, crash reports & health | judge score per request type with range bars, prompt version comparison with "inside the noise", crash-report switch, health & last backup | Recharts | **BE** judge scores, crash-report setting, backup status |
| 34 | Connect | done | | — |

### Phase 3. Workflow creator (builder + versions + triggers)

**Backend** (new, follows the JSON-to-LangGraph pattern):

1. Tables `workflow_definitions` (id, name, current_version) and `workflow_versions`
   (definition JSON, note, created_at) and `workflow_triggers` (kind: schedule / file change / new
   inbox item / calendar event / workflow finished, config, enabled).
2. Definition schema (zod on the client, the same rules in Python):
   `nodes[{id, type, config, position}]`, `edges[{source, target, kind: normal|yes|no|loop}]`,
   `variables`. Node types are a fixed registry: trigger, assistant, condition, loop, variable,
   sub-workflow, approval, end.
3. Validator: one trigger, at least one end, every node reachable, every node reaches an end, loops
   have a list, conditions have both branches, sub-workflows exist. Errors carry the node id.
4. Compiler: definition → LangGraph `StateGraph`, reusing the existing runner, checkpoints, resume,
   replay and branch. The three built-in graphs become read-only built-in definitions.
5. Endpoints: CRUD definitions, save version, list/compare/restore versions, check, simulate
   (dry run through the same compiler with tools in dry-run mode), triggers CRUD, run.

**Frontend**:

- Builder: React Flow canvas, node palette ("Add a step"), inspector for the selected node built with
  RHF + zod, Zustand store with `zundo` for undo/redo, dagre auto-layout, problems panel that
  focuses the node, Check / Simulate / Save version, "version 4 · unsaved changes", keyboard path
  kept (step buttons + links table).
- Versions page: version list, compare vX → vY as a definition diff, Restore, run history with
  Done/Undone and the steps undone, "What starts it" trigger list with switches.

### Phase 4. Verification per screen

1. Visual gate passes against the PDF crop (`maxDiffPixelRatio` agreed per screen).
2. axe: no violations. Layout audit: no overlaps at 1440/1280/1024/800.
3. Inert audit: every control has an effect.
4. Live smoke against the running backend for each write.

## 5. Backend work, collected

Priority A (unblocks many screens): tasks filters and total; settings write; structured action
results in assistant replies; workflow definitions, versions, triggers, compiler.
Priority B: rules CRUD + test; approvals carry rule, risk and recipients; audit filters; models
fallback order; contradiction "mark as correct"; memory usage counts.
Priority C: streamed chat replies (SSE); parallel step groups; judge scores and prompt comparison;
crash-report setting and backup status; custom assistants, plug-ins and MCP registry; note tags.

## 6. Decisions needed from you

1. **Send the PDF** (`Lumi_UI_Design_Document_v1.0.pdf`) so the visual gate uses exact pages, not
   photos.
2. **Scope of priority C**: build MCP/plug-ins, true streaming and judge scoring, or show them as
   "not available yet" for now.
3. **Order**: the table above goes shell → daily screens (tasks, notes, calendar, chat) → work
   screens → safety → workflow creator → monitoring. Say if the workflow creator should come earlier.
