# UI architecture: one flow, many screens

**Status.** Draft, pending the per-milestone research in `docs/ui/m*-plan.md`.

The design document has 30+ screens. Built one at a time, they would drift: four different
spinners, three different empty states, two ways to show a failed save. This document fixes the
**shape** every screen must take, so that a new screen is a new *content component* plugged into
an existing *flow*, never a new flow.

The rule in one line:

> **The frame is shared, the content is a parameter.** Every screen is the same state machine with
> different data and different labels.

---

## 1. The four kinds of screen

Every screen in the document is one of four shapes. That is the whole taxonomy.

| Shape | What it does | Screens |
| --- | --- | --- |
| **List** | Many records, filterable, paginated, virtualised | Tasks, Notes (results), Jobs, Runs, Audit, Memory, Approvals, Models, Workflows, Files |
| **Detail** | One record, read or edit, versioned | Task editor, Note editor, Event editor, Run detail, Rule editor, Workflow builder |
| **Stream** | Append-only output arriving over time | Chat reply, run timeline, import progress, indexing |
| **Flow** | A guided multi-step process with a decision | Connect, Approval, Conflict resolution, Erase confirmation, Export |

A screen may contain more than one shape (a list with a detail drawer is List + Detail), but each
region is one shape, and each shape is one shared component.

---

## 2. The six read states

Taken directly from the document's "List States · Loading, Empty, Error, Offline" page, which states
*"Every list screen uses the same six states. The skeleton has the shape of the real rows, so nothing
jumps when data arrives."*

| State | Trigger | What renders |
| --- | --- | --- |
| `loading` | First fetch in flight | Skeleton rows matching the real row shape; appears after 150 ms, visible ≥ 400 ms |
| `ready` | Data present | The rows |
| `empty` | Data present, zero records, no filter | Illustration + one-line reason + primary action |
| `noResults` | Zero records **because of a filter/search** | Illustration + "Try fewer words or remove a filter" + Clear filters |
| `error` | Backend answered with a failure | Illustration + the backend's message + Try again |
| `offline` | Backend unreachable | Illustration + "Showing the last list from HH:MM. Changes cannot be saved." + Retry now |
| `stale` | Data is older than a known change | Inline strip "Out of date. Changed elsewhere." + Refresh |

Two design rules that fall out of the table and must be enforced by the component, not by each screen:

- **`empty` and `noResults` are different states**, and the difference is *whether a filter is
  active*, not whether the result set is empty. Conflating them is the most common bug in this
  class of app.
- **`offline` is not `error`.** Offline means "we have old data and will not accept writes"; error
  means "the backend said no". They have different illustrations, different copy and different
  affordances, and the document draws them separately.

### The one state object

Every data region exposes the same discriminated union, whatever the data is:

```ts
type ReadState<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "empty" }
  | { status: "noResults"; query: string }
  | { status: "error"; error: ApiError }
  | { status: "offline"; lastGoodAt: string; data: T | null }
  | { status: "stale"; data: T; since: string };
```

`ReadState<T>` is the **only** thing a list or detail component accepts. A component that takes
`data | undefined | null | error | isLoading` is rejected in review, because it re-invents the
states per screen — which is exactly the drift this document exists to prevent.

---

## 3. The five write phases

Taken from the "Conflicts, Retries & Trash" page, whose "Save status, after a failed save" block
names three of the five (`Saved` / `Retrying 2 of 3` / `Not saved`), plus the conflict dialog and the
optimistic path implied by every editor.

| Phase | Meaning | UI |
| --- | --- | --- |
| `idle` | No pending change | Nothing, or "Saved just now" if there was a recent save |
| `saving` | Request in flight | Field/row disabled, subtle progress, "Saving…" |
| `saved` | 2xx | "✓ Saved just now" + timestamp |
| `retrying` | Transient failure, auto-retry scheduled | "Retrying 2 of 3 · same request, no duplicate" |
| `conflict` | 409 `version_conflict` / `merge_conflict` | The conflict dialog: yours / elsewhere / combined |
| `failed` | Non-retryable, or retries exhausted | "Not saved · kept here · Try again" |

```ts
type WriteState<T> =
  | { phase: "idle" }
  | { phase: "saving"; optimistic: T }
  | { phase: "saved"; at: string; version: number }
  | { phase: "retrying"; attempt: number; of: number }
  | { phase: "conflict"; mine: T; theirs: T; combined?: T; diff: DiffLine[] }
  | { phase: "failed"; error: ApiError; local: T };
```

The backend already gives us the primitives this needs, and they are not optional:

- `ETag` / `If-None-Match` → the `stale` read state, cheaply.
- `If-Match: "<version>"` → `conflict` is *detected by the server*, not guessed by the client.
- `Idempotency-Key` → `retrying` is safe, which is why the copy can honestly say "same request,
  no duplicate".
- `409 merge_conflict` with marked text → the "Combined result" branch of the conflict dialog.

**Every write in the app goes through one `useWrite` hook** that owns the Idempotency-Key, the
version, the retry schedule and the transition into `conflict`. No screen calls `fetch` for a write.

---

## 4. The run states (long work)

From "Jobs · Queue, Retries & Limits", "Runs · Timeline…", "Chat · Stopped, Dropped & Resumed" and
"Knowledge · Indexing & Repair". These all describe the same lifecycle with different nouns:

| State | Copy varies by domain | Shared affordances |
| --- | --- | --- |
| `queued` / `waiting` | "Waiting" | cancel |
| `running` | "Running · 62%" | cancel, progress |
| `paused` | "Paused" / "Waits for the failed step" | resume |
| `done` | "Done" / "Finished" | view result |
| `failed` | "Failed · gave up after 5 tries" | retry, view error |
| `stopped` | "Stopped by you" | continue |
| `resumed` | "Resumed after reconnecting · no text was repeated" | — |
| `undone` | "Step 5 failed → steps 3–4 undone" | replay |

One `<RunStatus>` component renders all of them; the domain supplies the noun and the extra
detail line.

---

## 5. The one fetch layer

```
UI component
   │  reads ReadState<T>
   ▼
useResource(key)            ← TanStack Query (pending M2 research), one client
   │  queryFn
   ▼
api client (typed, one place)   ← knows base URL, bearer token, error envelope, ETag, retry rules
   │  fetch
   ▼
127.0.0.1:8765/api/v1
```

Rules:

1. **One API client.** Every request goes through it. It owns the base URL, the token, the
   `Authorization` header, the error envelope (`{error: {code, message, request_id, details}}`),
   and the mapping from HTTP status + error code to `ReadState` / `WriteState`. Screens never see
   a raw `Response`.
2. **One query-key convention.** `["tasks"]`, `["tasks", id]`, `["tasks", id, "history"]`, so a
   write to a task invalidates its list, its detail and its history in one call.
3. **One error vocabulary.** The API's codes (`version_conflict`, `rate_limited`, `path_not_allowed`,
   `not_configured`, …) map to UI states in exactly one place. `not_configured` → the Connect flow,
   `offline` (fetch threw) → the offline state, `rate_limited` → retry-after countdown.
4. **Polling, not websockets, unless a milestone says otherwise.** The document's budget is
   "Polling while a job runs: every 2 s, otherwise every 15 s", which is a query-library setting,
   not a transport.

---

## 6. The component layers

```
ui/
├── app/          routes, providers, the shell  (M1)
├── flows/        Connect, Approval, Conflict, Erase, Export  (shared, one each)
├── screens/      one folder per screen; owns data + layout, not styling primitives
├── components/   the shared vocabulary:
│   ├── states/     Skeleton, EmptyState, ErrorState, OfflineState, NoResults, StaleStrip
│   ├── write/      SaveStatus, RetryCountdown, ConflictDialog
│   ├── run/        RunStatus, ProgressBar, RetryBadge
│   └── ...         Table, Badge, Banner, Toast, Dialog, Popover — the primitives
├── lib/          api client, query keys, hooks (useResource, useWrite, useRun)
└── assets/       tokens, icons, brand, fonts  (already present)
```

A screen is allowed to contain layout and domain logic. It is **not** allowed to contain:

- a spinner or skeleton of its own (use `states/Skeleton`)
- an "empty" message of its own (use `states/EmptyState`)
- a `fetch` call (use `useResource` / `useWrite`)
- a status colour without an icon and a word (the design forbids colour-only meaning)
- an `if (isLoading)` chain (use `ReadState`)

That short list is the whole enforcement story, and it is what "same flow everywhere" means in
practice.

---

## 7. How this maps to the milestones

| Milestone | Builds on the shared layer | Adds to it |
| --- | --- | --- |
| M1 | Shell, providers, API client, `ReadState` skeleton | Connect flow, banners, toasts |
| M2 | First real `useResource` / `useWrite` | The six states, the five phases, tables, diff |
| M3 | Same | Calendar + file browser as new List/Detail shapes |
| M4 | Same | The run states, the stream client |
| M5 | Same | Charts, cost display |
| M6 | Same | Progress-as-run, source citations |
| M7 | Same | Run timeline, provenance |
| M8 | Same | Approval/Erase flows, dry-run mode |
| M9 | Same | Routing explanation, sandboxed preview |
| M10 | Same | The one genuinely new shape: the node canvas |
| M11 | Applies to all | Dark theme, a11y gates, perf budgets |

Note that **M1 and M2 carry almost all the shared infrastructure**. If M2 ships one honest
implementation of `ReadState`, `WriteState`, `useResource` and `useWrite`, the remaining nine
milestones are mostly composition. That is the point of the ordering.
