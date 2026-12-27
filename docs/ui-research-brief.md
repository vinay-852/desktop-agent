# UI research brief

Shared context for the per-milestone research agents. Read this before researching.

## The product

**Lumi** is a local-first desktop AI assistant. A Python backend already exists in this repo
(`src/desktop_assistant/`) delivering milestones M1–M8: settings/logging/observability, a SQLite
data layer, a loopback HTTP API on `127.0.0.1:8765` with bearer auth, a durable job queue with
streaming, an LLM gateway on LangChain/LangGraph, knowledge/RAG, durable workflows + memory, and
a safety layer (policy, approvals, audit chain, PII redaction, export/erase).

The UI has **not been built yet**. It is being planned now from a ~62-page design document that was
transcribed page by page into `attachments/TRANSCRIPT.md`. Read that file — it is the source of
truth for every screen, state, measurement and motion value.

## Hard constraints (non-negotiable)

1. **Offline.** The app must run with no network. No CDN links, no Google Fonts, no icon CDN, no
   telemetry, no `posthog`/Sentry-style beacon. The design doc states a budget: *"Requests to other
   hosts: none (automated test)"*. Anything fetched at build time and vendored is fine; anything
   fetched at runtime is not.
2. **Localhost only.** The UI talks to `http://127.0.0.1:8765/api/v1` with a bearer token that the
   user pastes on first run (see `docs/API.md`). The token lives in session storage, never in the
   URL or logs.
3. **Single user.** No auth beyond one token. No multi-tenancy, no roles.
4. **Accessibility is a gate, not a nice-to-have.** The design doc requires WCAG AA, 4.5:1 text
   contrast, 2 px teal focus ring at 3:1, targets ≥32×32 px, never colour alone, `prefers-reduced-motion`
   respected, 200 % zoom, and a specific keyboard map (Ctrl K, Esc, Enter/Shift+Enter, Ctrl Z/Shift Z,
   arrows, Tab, `/`, `?`). Read the "Accessibility & Keyboard" page in the transcript.
5. **Performance budgets** (from "Motion & Performance Budgets"): first screen < 2.5 s; skeleton
   after 150 ms and visible ≥ 400 ms; feedback < 100 ms; streaming updates batched ≤ every 50 ms;
   long lists windowed past 200 rows; initial JS ≤ 350 KB gzip; CLS ≤ 0.1; INP ≤ 200 ms;
   Lighthouse A11y ≥ 95, Best practices ≥ 95, Performance ≥ 85.

## The one architectural rule: same flow everywhere

Every screen in this app is a list, a detail, a form, or a stream — and every one of them goes
through **the same six-state lifecycle**. Only the data and the labels change.

```
                  ┌──────────┐
        ┌────────▶│  loading │
        │         └────┬─────┘
        │              │ resolved
        │         ┌────▼─────────────────────────────┐
        │         │            ready                 │
        │         └──┬──────┬──────┬──────┬──────────┘
        │            │      │      │      │
        │        empty   stale  error  offline
        │            │      │      │      │
        │            └──────┴──────┴──────┘
        │              refresh / retry
        └──────────────────┘
```

The transcript's "List States · Loading, Empty, Error, Offline" page names exactly six:
`loading`, `empty`, `error`, `offline`, `no-search-results`, `stale`. Every list, table, calendar,
chat, job queue and audit log must render the same six states from one shared component set —
never a bespoke spinner or a bespoke "nothing here" message.

On top of that, every **write** goes through the same five-phase flow, which is why the design doc
has one "Conflicts, Retries & Trash" page and one "Save status" pattern:

```
idle → saving → saved | retrying(n) | conflict | failed
```

And every **long-running thing** (chat reply, job, workflow run, index, upload) uses the same
`running | paused | done | failed | stopped | resumed` vocabulary with the same progress, retry and
cancel affordances.

**Your research must serve this.** When you recommend a library, say explicitly how it expresses
these states and whether it lets one shared component own them. A library that forces a different
state model per screen is a cost, even if it is popular.

## The UI milestones (from the design doc's asset index)

The transcript's "Asset Index" page assigns illustrations to milestones M1–M10, which gives the
document's own milestone map. Extended to eleven by the screen sections:

| UI milestone | Theme | Screens |
| --- | --- | --- |
| M1 | Shell, connect, chat welcome | Connect · Address & Token; App Shell · Navigation & Banners; Settings; Chat welcome (empty) |
| M2 | Lists, states, conflicts | Tasks list & editor; Notes search & editor; Notes history/compare/restore; List States; Conflicts, Retries & Trash |
| M3 | Calendar, files, workspaces | Calendar week; Calendar month/time zones/clock changes; Event editor (repeats & date phrases); Files · allowed folders & browser |
| M4 | Jobs, streaming, uploads | Chat streaming; Chat stopped/dropped/resumed; Jobs queue/retries/limits; Reminders, briefing & uploads |
| M5 | Models, cost, assistants | Assistants · actions/safe text/cost; Models · providers/prices/default; Cost · per message/fallbacks/failures |
| M6 | Knowledge & RAG | Knowledge · indexing & repair; Knowledge · contradictions & quality |
| M7 | Runs, memory, meeting notes | Runs timeline/resume/replay/branch; Compare replays; Memory · facts/conflicts/control; Assistants · meeting notes |
| M8 | Safety & trust | Approval & dry run; Rules; Audit log & verify; Privacy/alerts/export/erase |
| M9 | Entry point, assistants, tools | Entry point · routing; Assistants · your own/plug-ins/outside tools; Presentation & email drafts |
| M10 | Monitoring & workflows | Workflow builder; Workflow versions/triggers/history; Cost forecast & what-if; Quality, crash reports & health |
| M11 | Theming, dark mode, handoff | Dark theme · chat; Dark theme · workflow builder; redlines; accessibility; motion budgets; asset index |

## What to research

For your milestone, find the **best-in-class, widely used, well-tested** libraries and patterns.
Do not limit yourself to Material 3 — that was one suggestion, not a requirement. Consider the
whole field, including non-Material options (shadcn/ui styles, Ant Design, Mantine, Park UI,
HeroUI, Radix/Base UI/React Aria primitives, Tailwind-based kits, headless-only approaches).

For each recommendation report:

- **What it is** (package, version as of late 2026, licence, weekly downloads if known)
- **Why it beats the alternatives** for *this* screen, with the trade-off stated
- **Health**: release cadence, maintenance status, whether it is in a maintenance-mode state
- **Offline story**: does it fetch anything at runtime? Any font/CDN/telemetry?
- **Accessibility**: does it handle focus, ARIA and keyboard, or do we own it?
- **State fit**: how it maps onto the six-state / five-phase model above
- **Bundle cost** where known, against the 350 KB gzip budget

Prefer libraries with a large user base and recent releases over clever-but-quiet ones. Prefer
copy-in (shadcn-style) source over opaque runtime packages where the design is bespoke.

## Output format

Return a markdown research report, not code. Structure:

1. `## Candidates` — a comparison table of everything you seriously considered (name, version,
   licence, downloads, health, verdict)
2. `## Recommendation` — one pick per problem, with a one-paragraph justification and the
   runner-up
3. `## How it serves the shared flow` — explicit mapping to the six states / five phases
4. `## Offline and accessibility notes`
5. `## Risks` — what could make this choice wrong, and the early signal
6. `## Open questions` — what a human must decide

Cite URLs for every claim about version, licence or maintenance status. If you are unsure, say so
rather than inventing a number.
