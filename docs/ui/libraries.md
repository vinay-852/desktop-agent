# UI library decisions

One record of every library the UI will use, what it replaces, and why. Each per-milestone plan
in `docs/ui/` cites the decision IDs here rather than re-arguing the choice.

**Read this before adding a dependency.** If a plan needs something not on this page, it says so
explicitly under "New dependency", and that is a review point.

Status of the research: ten of eleven milestone studies are complete (M1–M10). M11
(theming, accessibility gates, performance budgets) is still in progress and its rows are marked
*(pending)*.

---

## The stack in one table

| Concern | Decision | Version pinned | Licence | Replaces | Why |
| --- | --- | --- | --- | --- | --- |
| Build | **Vite** + React 19 + TypeScript | latest 7.x | MIT | Next.js, CRA | Desktop SPA over a loopback API; no SSR, no server to run. No SSR also removes the FOUC problem that themes libraries solve. |
| Language | **TypeScript**, `strict` | 5.9+ | Apache-2.0 | — | The API client and the state unions are the app's contract. |
| Styling | **Tailwind v4** over CSS variables from `tokens/tokens.css` | 4.x | MIT | MUI/Emotion, styled-components | The design is bespoke (12.5 px body, 18×22 padding). `@theme` maps the existing token file to utilities; no runtime CSS-in-JS. |
| Primitives | **React Aria Components** (`react-aria-components`) | 1.23.0 | Apache-2.0 | Radix Primitives, Base UI | Decided on reliability evidence, not popularity — see "Primitives: why React Aria" below. |
| Components | **Our own, on React Aria + the token file** (shadcn/ui read as a markup reference only) | — | — | Mantine, Ant Design, MUI, shadcn-as-dependency | The design is bespoke to the redlines. shadcn's default primitives are Base UI, which we rejected, so we own the markup rather than inheriting a second primitive layer. |
| Routing | **TanStack Router** | 1.172.x | MIT | React Router 8, wouter | Typed params/search, pathless layout routes for the shell, `notFoundComponent`, `activeProps` for the rail. Memory history so the token never enters a URL. |
| Server state | **TanStack Query v5** | 5.108.x | MIT | SWR, RTK Query | The only candidate with a real mutation lifecycle (`onMutate` → rollback → `onSettled`), which is exactly the five write phases. Pairs with `ETag`/`If-Match`/`Idempotency-Key`. |
| Client state | **Zustand** | 5.1.x | MIT | Redux Toolkit, Context-only | For cross-cutting UI modes (dry run, selected record) without re-rendering the tree. Server data never goes here. |
| Forms | **React Hook Form** + **Zod 4** | RHF 7.x, Zod 4.x | MIT | TanStack Form, Formik, Conform | Ubiquity, `useFieldArray` for the Settings and Rules tables, resolvers for Zod. Conform's progressive-enhancement value is nil in a SPA. |
| Tables | **TanStack Table v9** + hand-written `<table>` | 9.3.x | MIT | AG Grid, MUI Data Grid | Headless: we keep the markup, the ARIA and the design's row heights. Server-side paging means the grid libraries' main selling point is dead weight. |
| Virtualisation | **TanStack Virtual** | 3.15.x | MIT | react-window, virtua | Headless, measured heights, `overscan: 10` matches the doc's "rows in view plus about 10". Used only past 200 rows. |
| Charts | **Recharts 3** (+ hand-rolled SVG for sparklines and range bars) | 3.11.x | MIT | visx, Nivo, Chart.js, ECharts, Tremor | Declarative React composition, labelled axes, `accessibilityLayer`. Route-split because it is the heaviest single chunk. |
| Workflow canvas | **React Flow** (`@xyflow/react`) | 13.1.x | MIT | Rete.js, LiteGraph, Konva | The only canvas whose nodes are DOM elements, so a step can literally be a `<button>`. Ships `ariaLabelConfig`, focusable nodes/edges and a live region. |
| Auto-layout | **@dagrejs/dagre** | 3.1.x | MIT | `dagre` (dead), elkjs | The `@dagrejs` org fork is the maintained line (3.1.5, Dec 2026). elkjs is the upgrade path if compound nodes need it. |
| Undo/redo | **immer `produceWithPatches`** + a command stack | immer 10.x | MIT | zundo | Per-change granularity, and the patches double as the version-diff primitive. |
| Calendar | **FullCalendar** (Standard, MIT views only) | 7.2.x | MIT | react-big-calendar, Schedule-X | Accepts server-expanded occurrences; week/month grids, midnight spanning, `nowIndicator`, custom `eventContent`. Premium plugins stay uninstalled. |
| Date/time | **Temporal** (`temporal-polyfill`) + `Intl` | 1.x | MIT | Luxon, Day.js, Moment | `ZonedDateTime` is the only correct type for "15:00 IST · 10:30 CET". Native in all engines by Dec 2026, so the polyfill self-destructs. |
| Natural-language dates | **chrono-node** | 2.10.x | MIT | `natural`, date-fns parse | Parses "every wednesday 3pm" with match spans for the "Understood as…" echo. Recurrence words are mapped by us. |
| File tree | **react-arborist** | 5.3.x | MIT | React Aria Tree | Virtualised with the full ARIA tree keyboard contract. React Aria's Tree has no virtualisation. |
| Resizable panes | **react-resizable-panels** | 4.28.x | MIT | hand-rolled splitter | Keyboard-resizable, zero dependencies; reused by contradictions and compare-replays. |
| Diff | **jsdiff** (`diff`) + our own viewer | 10.x | BSD-3 | react-diff-viewer-continued | We need `+`/`−` text markers and a three-way "Combine" pick, which a display-only split view cannot express. |
| Markdown | **react-markdown** + `remark-gfm` + `rehype-sanitize` | 10.1 / 4.x / 6.x | MIT | marked/DOMPurify pipelines | Renders React elements, never `innerHTML`; raw HTML is ignored by default. **Never add `rehype-raw`.** |
| Syntax highlighting | **Prism** (small language set) | 1.30.x | MIT | Shiki, highlight.js | ~8–26 KB versus 57–72 KB for a minimal Shiki bundle. Code is shown, never run. |
| Streaming transport | **`fetch` + `eventsource-parser`**, hand-written client | 4.1.x | MIT | `@microsoft/fetch-event-source`, `EventSource` | POST bodies and `Authorization` headers, which `EventSource` cannot send. `AbortController` gives "Stopped by you". |
| Toasts | **sonner** | 2.0.x | MIT | react-hot-toast | `role=status`, stacking, actions, 5 s default — matches the design's toast spec. |
| Icons | **Lucide** (already in `ui/assets/icons`) | 0.577.0 | ISC | — | The design document specifies Lucide at 1.5 px stroke; the set is vendored. |
| Fonts | *(pending M11)* | — | — | Google Fonts, CDN | Must be vendored `.woff2`; the doc says "one font" but never names it. |
| Motion | *(pending M11)* | — | — | framer-motion by default | The token set is six durations and two easings; CSS transitions may be enough. |
| UI testing | **Playwright** + `@axe-core/playwright` | 1.66 / 4.14 | MIT | — | Drives the browser UI directly; axe runs against every reachable state. |
| Path generation | **`xstate/graph` v5** (`getShortestPaths`, `getSimplePaths`) | xstate 5.33 | MIT | `@statelyai/test` (2.0 beta) | Stable enumeration of every reachable path through a declared model — the DFS the owner asked for, without a beta dependency. |
| Data generation | **fast-check** (fixed seed) | 5.0.1 | MIT | — | Exhaustive where the domain is finite, property-based with shrinking where it is not. |

---

## Resolved by the owner (27 Dec 2026)

| Question | Decision | Consequence |
| --- | --- | --- |
| Desktop shell | **Browser over `127.0.0.1`** | No native shell, no native dialogs. A folder is named by a validated absolute path (M6). Performance is measured in a real browser. No Tauri or Electron dependency. |
| Font | **Inter**, vendored as `.woff2` | Replaces the Montserrat guess. The logo lockup stays Montserrat (it is a brand asset, not UI type); `--font-sans` becomes Inter. |
| Headless primitives | **React Aria Components** | See below. Base UI is dropped. |
| Windowing | **TanStack Virtual past 200 rows** | The document's "built by hand" line is read as describing the concept, not banning libraries. We still own markup and ARIA. |

### Primitives: why React Aria, not Base UI

The brief was "choose whichever is most reliable". On the evidence, that is React Aria
Components, despite Base UI being shadcn/ui's default:

| Signal | React Aria Components | Base UI |
| --- | --- | --- |
| Stable since | Dec 2023 (hooks since Jun 2020) | Dec 2025 |
| Minor releases in the 1.x line | 23 | 10 |
| Documented components | ~54 | 37 |
| Screen readers named in the docs | **5, across 8 browser pairings** | **none** |
| Published a11y testing | Yes — `@react-aria/test-utils`, published research | No |
| Date/time and tree components | **Yes** (both needed by M3 and M6) | No |
| Current version | 1.23.0 (Dec 2026) | 1.10.0 (Dec 2026) |
| Licence | Apache-2.0 | MIT |

Sources: [Untitled UI comparison](https://www.untitledui.com/blog/base-ui-vs-react-aria),
[dbggr comparison](https://dbggr.dev/articles/headless-react-ui-libraries-compared/),
[InfoQ on Base UI 1.0](https://www.infoq.com/news/2026/02/baseui-v1-accessible/).

The deciding factor is the accessibility gate: A2 in `constraints.md` is pass/fail, and React Aria
is the only candidate that **names the screen readers it tests against**. Base UI documents none.
React Aria also ships the date and tree components that M3 and M6 would otherwise force us to build
or take from a second library.

Costs accepted: Apache-2.0 instead of MIT (no practical difference for this use), a larger bundle,
and a more verbose API. The bundle is mitigated by importing per component.

**This replaces shadcn/ui as the component source too.** shadcn/ui's default is Base UI, so the
shadcn copy-in path is no longer the default. Components are built on React Aria with the token file
from `ui/assets/tokens/tokens.css`; shadcn may still be used as a *reference* for markup, not as a
source of primitives.

---

## Decisions that changed because of the research

Recorded because each one was a plausible default that the evidence overruled.

1. **Not Material 3.** `@material/web` is in **maintenance mode** with no roadmap
   ([m3.material.io/develop/web](https://m3.material.io/develop/web)); Google moved the engineers
   off it. The design document never asked for Material — it specifies Lucide icons, a 4 px grid
   and its own teal palette. Material would have fought all three.

2. **Not Radix.** shadcn/ui made **Base UI the default in July 2026**
   ([changelog](https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default)) and Radix is now
   patch-only. New code starts on Base UI.

3. **Not a layout library.** The shell is three fixed grid tracks (218 / 200 / 64 px) plus a 54 px
   bar. Mantine's `AppShell` models collapse/hide, not a rail that changes width; it would drag in a
   provider and a theme system to solve a problem that is three media queries.

4. **Not AG Grid or MUI Data Grid.** The design says *"The backend does the search, sort and
   paging."* Client-side sorting/paging is what those libraries sell. They cost 100–200 KB and bring
   their own accessibility model, which would override the document's keyboard map.

5. **Not a rich-text editor.** Notes merge by **line** (`base_version` in `API.md`), and the history
   view diffs lines. ProseMirror or Lexical document models work against both. A textarea plus
   markdown preview keeps the merge contract honest.

6. **Not Tremor.** Frozen on React 18 and Recharts 2; the team joined Vercel and new work goes to
   shadcn/ui.

7. **Not `dagre`.** The `dagre` package is dead; the **`@dagrejs/dagre`** fork is the maintained line.

8. **Not `@microsoft/fetch-event-source`.** Unmaintained since 2021. The replacement is ~150 lines
   over `eventsource-parser`.

---

## The library that each milestone adds

Keeps the dependency list honest: nothing arrives before the milestone that needs it.

| Milestone | Adds | Cumulative gzip estimate |
| --- | --- | --- |
| M1 | Vite/React/TS, Tailwind, Base UI, shadcn source, TanStack Router + Query, RHF + Zod, sonner, Lucide | ~120 KB |
| M2 | TanStack Table, TanStack Virtual, jsdiff | ~155 KB |
| M3 | FullCalendar, temporal-polyfill, chrono-node, react-arborist | ~245 KB |
| M4 | eventsource-parser, react-markdown, remark-gfm, rehype-sanitize, Prism | ~275 KB |
| M5 | Recharts (route-split) | ~285 KB initial, chart chunk separate |
| M6 | react-resizable-panels | ~290 KB |
| M7 | — (composition only) | ~290 KB |
| M8 | Zustand (dry-run mode) | ~292 KB |
| M9 | — (platform `iframe sandbox`, `Blob`) | ~292 KB |
| M10 | React Flow, @dagrejs/dagre, immer | ~350 KB, route-split |
| M11 | Fonts (vendored), motion decision | budget audit |

The 350 KB budget from the design document is for **initial** JS; M5 and M10 are both route-split,
so their chunks load on demand.

---

## Deliberately not used

| Thing | Why not |
| --- | --- |
| Redux Toolkit | No global mutable store to justify it; TanStack Query owns server data, Zustand owns two UI flags. |
| XState | The routing card and the connect flow are the only stateful processes, and both are small discriminated unions. Revisit only if a flow gains learned branches. |
| ProseMirror / Lexical / TipTap | Break line-based merge and line diffs. |
| `react-diff-viewer-continued` | Display-only; cannot express the three-way "Combine" choice the design draws. |
| `react-sparklines` | Unmaintained; the sparkline is 30 lines of SVG. |
| Uppy / tus-js-client | The backend has no upload endpoints yet, and no tus protocol. Revisit when M4's upload API exists. |
| `file-saver` | `Blob` + `URL.createObjectURL` is six lines. |
| next-themes | Solves SSR flash we do not have. |
| Any CDN: fonts, icons, polyfills, analytics | Forbidden by the "no requests to other hosts" budget. |

---

## Testing strategy: exhaustive where it is possible, bounded where it is not

The owner asked to "try all and test all cases". That is achievable for a *model* and impossible for
an unbounded *UI*, and the difference matters, so it is recorded here rather than discovered later.

**What is exhaustive.** `xstate/graph`'s `getSimplePaths` returns **every simple path** through a
declared state machine — all reachable states, all event orderings, no repeats. For a machine with
`n` reachable states this is the complete path set, and it is deterministic: same model, same paths,
same order. For M1's Connect machine (5 states, 7 events) that is a handful of paths, all of which
run.

**What cannot be exhaustive.** The state space grows exponentially with the number of concurrent
components — the "state explosion problem". A UI whose states are sequences of events has an
unbounded number of them, which is why the literature says exhaustive GUI testing "is not used in
practice". So the plan is layered by what each layer can actually promise:

| Layer | Guarantee | Mechanism |
| --- | --- | --- |
| Flow logic | **Exhaustive** over the model — every simple path | `xstate/graph` `getSimplePaths` |
| Finite inputs (theme × width × rail × banner) | **Exhaustive** — the full cross product | A generator, no sampling |
| Unbounded inputs (setting values, paths, tokens) | Bounded + shrinking | `fast-check` with a fixed seed, plus explicit boundary values |
| Rendered output | Every state reached by the above, asserted | Playwright + axe + visual snapshots |

The honest claim is therefore: **every path through every declared model, every combination of every
finite input, and a seeded property suite for the infinite ones** — not "every possible case", which
no tool can deliver.

## Open decisions

None of the blocking ones remain. What is left is lower-stakes and can be answered during M1:

1. **Motion library.** Six durations and two easings may be CSS alone. Default: CSS plus a
   `useReducedMotion` hook; add a library only if it earns its bytes.
2. **Whether the "Connect" screen offers a token generator.** The CLI has `desktop-assistant api token`;
   the UI could show the command instead of asking the user to go find it.
3. **Mono font.** The transcript never names it. Default: a system monospace stack, no download.

## Questions the codebase already answered

Recorded so they are not re-asked. Each was an open question in the milestone research:

| Question | Answer | Evidence |
| --- | --- | --- |
| Does streaming support resume? | **Yes.** `Last-Event-ID` with a ring buffer. | `jobs/streams.py:5`, `MAX_BUFFER = 500` |
| Is there one live feed or one per resource? | **Both**: `/api/v1/events` (global) and `/api/v1/jobs/{id}/events` (per job). | `routes.py:107`, `routes.py:105` |
| Are uploads resumable? | **Yes.** Start, append (`PUT`), complete, cancel. | `routes.py:112-116` |
| Do lists send `ETag`? | **Yes**, single records return `ETag` and answer `304` on `If-None-Match`. | `routes.py:220-225` |
| Is notes merge line-based? | **Yes.** `base_version` triggers `merge_conflict`. | `routes.py:51`, `:321-331` |
| Is there an approval expiry? | Yes — approvals expose approve/reject; expiry is backend-held. | `routes.py` approvals routes |
| Is erase a single call? | **Yes.** `POST /api/v1/data/delete`. | `routes.py:188` |
| Is export a file? | **Yes.** `GET /api/v1/data/export`. | routes |
| Are M5/M6/M7/M8/M10 APIs real? | **Yes.** 109 endpoints registered, covering models, costs, contradictions, eval, runs, memories, audit, approvals, workflows. | `routes.py` |
