# UI M2 - Lists, states and conflicts: plan

**Scope.** M2 builds the shared read and write machinery that every later milestone reuses: the six
list states as one component set, the five write phases with optimistic updates and rollback, the
conflict dialog, the data table, the windowed list, the diff viewer, and the first two real editors
(Tasks and Notes). This is the milestone that decides whether the rest of the app is consistent or a
pile of per-screen variations, so it carries more design weight than its screens suggest.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified by `scripts/check_ui_constraints.py`. The library decisions
(TanStack Query/Table/Virtual, jsdiff, the write phases) are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Each screen grows its own loading and empty handling despite the shared component | High | High | Review rule: a screen may not contain `isLoading`, a spinner, or an empty message. The six-state renderer is the only path, and a lint rule bans `fetch` outside `ui/lib/api` |
| Optimistic writes lose user text when a `409` arrives | High | High | `onMutate` snapshots, `onError` restores the snapshot *and* keeps the user's unsaved draft; the conflict dialog shows mine, theirs and the combined result, never a silent discard |
| A retried save creates a duplicate record | Medium | High | One `Idempotency-Key` per user action, generated before the first attempt and reused by every retry; a test asserts the key is stable across a simulated failure |
| "Changed elsewhere" is never detected because list endpoints send no `ETag` | Medium | Medium | Confirm which endpoints send `ETag` early; if lists do not, drive `stale` from mutation invalidation and the hooks feed, and record the limitation |
| The six states are conflated: `empty` and `no-results` look the same | Medium | Medium | The component takes an explicit discriminant; a test asserts the no-results copy appears only when a filter is active |
| Virtualisation breaks keyboard navigation and screen readers | Medium | Medium | `aria-rowcount`/`aria-rowindex`, arrow/Home/End/PageUp-Down, and the rendered-window DOM the design prescribes; tested with a keyboard-only pass |
| The diff viewer fails the "never colour alone" rule | Medium | Medium | `+`/`−` text markers and `aria-label`s on changed lines, not colour |
| Notes are assumed plain text and turn out to be rich text | Medium | High | Confirm the note body shape from `GET /api/v1/notes/{id}` before building the editor; if rich, revisit before M6 |

## Assumptions

1. The backend does search, sort and paging (`TRANSCRIPT.md:460`), so the table is server-driven;
   client-side sorting and filtering are not implemented.
2. `ReadState` has seven variants (`loading`, `ready`, `empty`, `noResults`, `error`, `offline`,
   `stale`) and `WriteState` has six (`idle`, `saving`, `saved`, `retrying`, `conflict`, `failed`).
3. A write sends `If-Match: "<version>"`; a `409 version_conflict` becomes `conflict`, never a
   generic error. A `409 merge_conflict` carries marked text and becomes the combined result.
4. Retries are automatic for transient failures only, with backoff, and the UI shows
   "Retrying n of m · same request, no duplicate" while they happen.
5. Lists are windowed only past 200 rows using TanStack Virtual; below that they render fully. The
   document's "built by hand" line is read as describing the concept, not banning libraries, but we
   still own the markup and the ARIA.
6. Filters, sort, page and tab live in typed search params so a reload and the back button preserve
   them, and "Clear filters" is a single param reset.
7. Notes merge by line using `base_version`; the editor is a textarea with a markdown preview, not a
   rich-text document model.
8. The diff viewer renders read-only history comparison and the interactive three-way combine from
   one component.
9. Trash is a soft-delete view of the same list, not a separate screen.
10. Every list screen gets the same six states with the same illustrations from `ui/assets`.

## What the brief does not tell us

- **Is `empty` when a filter is set, or when the collection is?** The collection. A filtered view
  that matches nothing is `noResults`, with different copy and a Clear-filters action.
- **Does offline block writes?** Yes. Offline is a read state with cached data and an explicit
  "changes cannot be saved" statement; the write path refuses rather than queueing, because the
  backend is local and a queue would hide a dead server.
- **What happens to a conflict when the user closes the dialog?** The local draft is kept in the
  editor and marked "Not saved · kept here"; nothing is lost and nothing is overwritten.
- **Are retries visible?** Yes, by name and count, because "same request, no duplicate" is a promise
  the user can only trust if they can see it.
- **Is the history view a diff or a list?** Both: a version list on the left, a comparison on the
  right, with the combined result only in the conflict path.
- **Does restoring a version overwrite?** No: it creates a new version, so history is never lost.
- **What is the search highlight source?** If the API returns match offsets, use them; otherwise
  highlight the query string case- and diacritic-insensitively.

## Definition of done

- [ ] One six-state component set exists and is used by Tasks, Notes results and Trash; a review
      rule and a lint check prevent a screen from rendering its own loading or empty state.
- [ ] `empty` and `noResults` render different copy, and a test proves the distinction.
- [ ] A save shows Saved, Retrying n of m, or Not saved; the optimistic row appears immediately and
      rolls back on failure while the draft survives.
- [ ] A simulated `409 version_conflict` opens the conflict dialog with mine, theirs and the
      combined result; choosing Combine produces the merged text.
- [ ] A retried save reuses its `Idempotency-Key`; a test asserts one record is created.
- [ ] The Tasks table paginates and sorts server-side, supports selection, and exposes
      `aria-sort` and row counts.
- [ ] A 1,000-row list windows past 200 rows, keeps the scrollbar's full length, and is navigable by
      keyboard.
- [ ] The history comparison marks added and removed lines with `+`/`−` text as well as colour.
- [ ] Filters, sort, page and tab survive a reload and a back navigation.
- [ ] Offline shows cached rows with the "last updated" time and refuses a write with a clear reason.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-empty-list.svg` | Empty lists (tasks, notes, runs) |
| `ill-empty-search.svg` | No search results |
| `ill-offline.svg` | Backend not reachable |
| `ill-error.svg` | Something failed |
| `ill-conflict.svg` | Changed elsewhere |

## Result (implemented)

Built in `ui/src`: `lib/queries.ts` (the one read and write layer), `components/write/SaveStatus`,
`components/diff/LineDiff`, `screens/Tasks.tsx`, `screens/Notes.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | **110.17 kB gzip** (budget 350 kB) |
| `npx playwright test` | **46 passed** (M1 + M2) |
| `python3 scripts/check_ui_constraints.py` | in sync |
| `python3 scripts/audit_ui_plans.py` | all covered |

### What the shared layer now guarantees

- **Six read states** in one `ReadStateView`, driven by one `useList`. `empty` and `noResults` are
  separated by *the user's search term*, not by whether a default view returns rows — the bug the
  first version had.
- **Five write phases** in one `useWrite`: a stable `Idempotency-Key` per run, `If-Match` from the
  record version, automatic retry with backoff, `409 version_conflict` mapped to the conflict
  choice rather than a generic failure, and the user's text kept on failure.
- **Offline keeps cached rows** behind the banner instead of blanking the screen.

### Bugs the tests found

1. **`empty` was unreachable on Tasks**: the status selector passed `filterActive=true`, so an empty
   unfiltered list said `No matches for "open"`. The distinction is now the user's search term.
2. **Offline discarded cached data** (`data: null`), so the rows the design says to keep showing
   disappeared. The cache is now read back from the query client.
3. **The link colour was 4.43:1** on the teal-tinted selected row — inside the tint, outside the
   budget. A separate `--link-strong` clears 5.56:1 on that surface.

### What is not yet done

- History shows the most recent earlier version only; a full version list and the interactive
  three-way "Combine" belong with the conflict dialog's server-side marked text, which needs
  `merge_conflict` details from the backend.
- Virtualisation past 200 rows is not wired: the lists here are paginated by the backend at 50 rows,
  so windowing has nothing to do until the audit log arrives in M8.

## Out of scope for M2

Calendar, files, chat, jobs, models, cost, knowledge, runs, memory, safety, workflows. Dark theme
polish (M11). Charts.
