# UI M1 - Shell, connect and chat welcome: plan

**Scope.** M1 delivers the frame every later screen sits inside: the application shell (left rail,
top bar, banner slot, status pill), the first-run Connect flow, the Settings editor, the empty Chat
welcome, and the shared plumbing underneath all of it — the typed API client, the query layer, the
`ReadState` / `WriteState` unions, the toast and banner systems, and the theme provider. It is not a
feature: no list, no editor, no model call.

The design authority is `attachments/TRANSCRIPT.md`. The constraints are `docs/ui/constraints.md`
(verified against the transcript by `scripts/check_ui_constraints.py`). The library decisions are
`docs/ui/libraries.md`; this plan does not re-argue them.

**Scope note, quoted from the transcript.** The asset index (`TRANSCRIPT.md:1360-1372`) assigns
**Chat welcome** and **backend not reachable** to M1, and names no illustration for the app shell,
Connect or Settings. So the document does not say which milestone the shell belongs to. It ships in
M1 here as a derived decision (register row **B7**) because nothing is reachable without it. If that
inference is wrong, M1 reduces to the two screens the index names and the shell becomes its own
milestone.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A CDN dependency slips into the shell (font, icon, polyfill) and breaks the "requests to other hosts: none" budget | High | High | Fonts, icons and tokens are vendored under `ui/assets/`; the automated no-external-host test (A1.1) lands with the shell, not later, so the first violation fails CI |
| The six states get re-invented per screen because M1 ships no shared state component | High | High | `ReadState` and the six-state renderer are built here, against the Connect flow and Settings, before any list exists to copy |
| The token leaks into a URL, a log or a screenshot | Medium | High | Memory-history router; token in `sessionStorage` only; the Connect field is `type=password`; a test asserts the token never appears in `location` or `document.title` |
| The shell is built for 1280 px and breaks at 1024 and below | Medium | Medium | The three rail widths (218 / 200 / 64) are one component with three breakpoints, tested at each width |
| React Aria's bundle is heavier than a smaller primitive set would be | Medium | Low | Import per component, never the package root; measure the shell route against the 350 KB budget in M1 rather than at the end |
| Status colours lose their meaning in the theme switch | Medium | Medium | Status is always icon + word (A2.4); a contrast test runs on both themes |
| The shell's own loading path is slow, so the first screen misses 2.5 s | Low | Medium | The shell renders from local state only; no data fetch gates first paint |

## Assumptions

1. The UI is a Vite single-page app served in a **browser** at `http://127.0.0.1:8765/`, talking to
   `/api/v1` on the same origin. There is no Tauri or Electron shell.
2. Routing is TanStack Router with **memory history**, so the access token can never appear in a URL.
3. The token is held in `sessionStorage` and nowhere else. It is cleared when the tab closes.
4. One API client owns the base URL, the `Authorization` header, the error envelope and the mapping
   from status codes to UI state. No component calls `fetch`.
5. `ReadState<T>` and `WriteState<T>` (defined in `docs/ui-architecture.md`) are the only shapes a
   screen accepts for data and for a pending write.
6. The theme is `light | dark | system`, persisted locally, applied before first paint by an inline
   script so there is no flash of the wrong theme.
7. The typeface is **Inter**, vendored as `.woff2` under `ui/assets/fonts/` with a system fallback
   stack; the app must render acceptably before it loads.
8. Toasts are bottom-right, 5 s, never over the composer, four variants (success, warning,
   error-with-retry, info-with-action).
9. Banners occupy one slot under the top bar, ordered by severity; overflow is listed in the status
   pill menu.
10. Connect has three reachable outcomes: first run, wrong token (`401`), backend unreachable
   (network error or an 8 s timeout). Each has its own copy and its own next step.
11. Settings is a table of rows, each showing its value, where the value came from, and whether a
    change applies now or needs a restart. A wrong value is explained at the field.
12. The Chat welcome is an empty state with a greeting and three suggestion chips; it is not a chat.
13. Nothing in M1 requires the backend to be running: with no backend, the shell still renders and
    shows the offline state.

## What the brief does not tell us

- **Does the shell exist before a token is set?** Yes, but only the Connect screen. The rail, top bar
  and banners are hidden until a token is accepted, because every destination behind them needs it.
- **What does "backend unreachable" mean when the tab is fresh?** The client probes `/api/v1/health`
  once on mount; a failure shows Connect's unreachable variant, not a blank shell.
- **Where does "today's cost" in the top bar come from?** From the health/status response. If the
  backend has no cost yet, the pill shows nothing rather than `$0.00`.
- **Is Settings a form or a table?** Both: a table whose editable cells are form fields. The
  metadata columns are read-only text, which is why a field-array form fits better than a settings
  schema form.
- **What happens when a setting needs a restart?** The row shows "Needs restart" and the save action
  offers a restart, but M1 does not implement restarting — it links to the CLI instruction.
- **Is the theme a backend setting or local?** Local in M1 (it must apply before the backend is
  reachable); it may migrate to the settings layer later.
- **What is the 404?** A route-level `notFoundComponent` with the design's `ill-not-found.svg`,
  reachable only with a token.

## Definition of done

- [ ] `ui/` builds with `vite build`; the initial route's JS is measured and recorded against the
      350 KB gzip budget.
- [ ] The shell renders at 1280, 1024 and 800 px with rails 218 / 200 / 64 px, measured.
- [ ] Connect handles all three outcomes, with fields locked and a spinner during the 8 s attempt.
- [ ] A wrong token produces a `401` field error on the token input and an amber banner; an
      unreachable backend produces a rose banner and the "Try this" list.
- [ ] The token never appears in `location.href`, `document.title`, or any `console` call (tested).
- [ ] `ReadState` and its six-state renderer exist and are used by Connect and Settings; no screen
      contains its own spinner or empty message.
- [ ] Settings renders every row with value, source and applies-now/needs-restart, and a wrong value
      shows its explanation at the field.
- [ ] Toasts render all four variants; banners render all five; the status pill opens its details
      popover and lists overflowed banners.
- [ ] Light, dark and system themes work with no flash on reload; a contrast test passes on both.
- [ ] Inter is vendored locally and the app renders in the fallback stack before it loads; no font request leaves the machine.
- [ ] The keyboard map's M1 subset works: `Ctrl K`, `Esc`, `/`, `?`, `Tab`.
- [ ] An automated test asserts that no request leaves for a host other than `127.0.0.1:8765`.
- [ ] Every reachable path of the Connect machine is enumerated with `xstate/graph` `getSimplePaths`
      and run against the app; the full cross product of theme × width × rail × banner is exercised.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-empty-inbox.svg` | Chat welcome |
| `ill-offline.svg` | Backend not reachable |

## Result (implemented)

Built in `ui/`. Verified on this machine with Node 26.15.1 installed project-locally at
`.toolchain/` by `ui/bootstrap.sh`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | 331.74 kB raw / **101.97 kB gzip** (budget 350 kB) |
| `npx playwright test` | **31 passed** |
| `python3 scripts/check_ui_constraints.py` | 31 pinned quotes in sync |
| `python3 scripts/audit_ui_plans.py` | 11 milestones, 43 screens, 11 illustrations |

### Exhaustive path coverage

`ui/scripts/paths.mjs` enumerates every simple path through the Connect machine with
`xstate/graph`, importing the **real** machine rather than a copy. It currently finds 4 states and
4 simple paths. The spec re-derives the set and asserts the count, so adding a transition without
adding a test fails rather than silently shrinking coverage.

`badToken` is reachable only through a rejected-token *error*, which graph traversal does not fire
(actors are not invoked during enumeration). It is therefore covered by scenario tests instead. This
is recorded rather than hidden: it is the boundary of what the model can promise.

**A model bug this found.** The first machine kept an `attempts` counter in context. That made the
state space infinite — no state ever repeated, so `getSimplePaths` never terminated and Playwright
ran out of memory. The counter now lives with the caller, and the constraint ("context must stay
finite") is written at the top of `machine.ts`.

### Bugs the tests found

1. **The Connect screen owned a second machine** that never probed, so no error ever rendered. The
   machine now lives in `App` and `ConnectScreen` is a pure renderer.
2. **Primary button was 2.48:1** white-on-teal, failing the 4.5:1 checklist. `--primary` is now
   `#0b7f76` (4.87:1).
3. **Success green was 3.51:1** on white. Retuned to `#0b7a45` (5.41:1), with separate dark-theme
   status colours because the light values fail on a dark surface.
4. **Rail labels were `display:none` below 1024 px**, which removed the buttons' accessible names.
   They are now visually hidden and still announced.
5. **Unreachable was shown as a shell banner**, contradicting the transcript, which keeps all three
   connect failures on the card ("a wrong token (amber), no backend (rose) … are three separate
   messages with a clear next step").

### What is not yet done

- Settings persists nothing: the Save button has no backend call, because M1 has no settings write
  endpoint in scope. The rows render and validate, which is what the milestone asks for.
- The Chat welcome renders the empty state; there is no composer, which belongs to M4.
- Illustrations are still absent from `ui/assets/illustrations/`; the states use text glyphs until
  the real SVGs arrive.

## Out of scope for M1

Tasks, notes, calendar, files, chat with messages, jobs, models, cost, knowledge, runs, memory,
safety screens, workflows, monitoring. Streaming. Any write other than a setting change.
