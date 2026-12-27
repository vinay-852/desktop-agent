# UI plan index

The UI is built in eleven milestones taken from the design document's own asset index and screen
sections. **`attachments/TRANSCRIPT.md` is the source of truth**; everything here serves it.

| File | What it is |
| --- | --- |
| `../ui-architecture.md` | The shared flow: four screen shapes, six read states, five write phases, the fetch layer |
| `constraints.md` | Every constraint, quoted from the transcript with line numbers, plus derived ones kept separate |
| `libraries.md` | One decision per concern, what it replaces, and why |
| `m1-plan.md` … `m11-plan.md` | One plan per milestone, in the repository's existing plan format |

Verify the constraints still match the transcript:

```sh
python3 scripts/check_ui_constraints.py
```

## Order and dependency

```
M1 shell ──▶ M2 lists ──▶ M3 calendar/files
                  │
                  ├──▶ M4 streaming ──▶ M5 models/cost
                  │                        │
                  ├──▶ M6 knowledge ───────┤
                  ├──▶ M7 runs/memory ─────┤
                  ├──▶ M8 safety ──────────┤
                  ├──▶ M9 assistants ──────┤
                  └──▶ M10 workflows ──────┘
                                          ▼
                                     M11 theme/a11y/perf
```

M1 and M2 carry nearly all the shared infrastructure. Everything after them is composition of the
same states, so a milestone that invents a new state is a review failure, not a feature.

## Milestones at a glance

| | Theme | Adds | Main risk |
| --- | --- | --- | --- |
| M1 | Shell, connect, settings | Frame, API client, `ReadState`, theming | A CDN dependency slips in |
| M2 | Lists, states, conflicts | Six states, five phases, table, diff | Per-screen state drift |
| M3 | Calendar, files | Occurrences, zones, tree | Calendar can't meet a11y gate |
| M4 | Streaming, jobs | Stream client, run states | A stopped stream retries itself |
| M5 | Models, cost | Charts, safe text | Rendering model output as HTML |
| M6 | Knowledge | Progress, contradictions, citations | Hover-only citations |
| M7 | Runs, memory | Timeline, provenance | Failure hides successes |
| M8 | Safety | Approvals, dry run, audit | Dry run says "Done" |
| M9 | Entry, tools | Routing, sandbox | Unsandboxed preview |
| M10 | Workflows | Node canvas, forecast | Canvas unusable by keyboard |
| M11 | Theme, a11y, perf | Dark mode, gates | a11y left to the end |

## Decisions made (27 Dec 2026)

| Question | Decision |
| --- | --- |
| Desktop shell | **Browser over `127.0.0.1`** — no native shell, no native dialogs |
| Font | **Inter**, vendored as `.woff2` |
| Primitives | **React Aria Components** — chosen on published screen-reader testing, not popularity |
| Windowing | **TanStack Virtual** past 200 rows |

Reasoning for the primitive choice, and the questions the codebase already answered (streaming
resume, upload resume, ETags, notes merge, and the M5–M10 endpoints), are in `libraries.md`.

## What still needs a human

Only low-stakes items remain, all answerable during M1:

1. Whether the Connect screen shows the `desktop-assistant api token` command for convenience.
2. Whether motion needs a library at all, or CSS plus a reduced-motion hook is enough.
3. The mono font family (default: a system monospace stack, no download).
4. A re-shoot of the design document's unreadable final page, in case it carries requirements.
