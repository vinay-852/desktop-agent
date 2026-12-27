# UI M7 - Runs, memory and meeting notes: plan

**Scope.** M7 exposes the machinery: a run's steps including the ones that ran in parallel and the
one that failed, the ability to resume, replay or branch from a step, a comparison of two runs, the
memory the assistant holds with its provenance, and meeting notes turned into decisions and actions.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A failed step hides the steps that succeeded | Medium | High | Parallel steps render side by side and the failure is local to its step; the run is "partly failed", not "failed" |
| A resumed run repeats completed steps | Medium | High | Resume continues from the recorded step; a test asserts completed steps are not re-executed |
| A remembered fact has no visible source, so it cannot be trusted or corrected | Medium | High | Every fact carries provenance, and "why does Lumi know this?" quotes the source and shows where it was used |
| A conflicting memory silently wins one side | Medium | Medium | Conflicts are shown as needing a choice, with keep, replace and keep-both |
| A replay overwrites the original result | Medium | Medium | A replay is a new run; making it the main result is an explicit action |
| The timeline is built as a graph and becomes unreadable and inaccessible | Medium | Medium | It is an ordered list of steps with parallel groups rendered side by side, not a node canvas |

## Assumptions

1. A run records each step's name, duration, cost, outcome and inputs.
2. A step can be resumed from, replayed with changes, or branched.
3. A comparison shows the two runs' steps joined by identity, with same, changed, new and dropped
   markers.
4. A memory fact has a source, a confidence, a use count and a state (active, merged, dropped,
   conflicting).
5. Deleting a fact stops it being used, and the UI says so.
6. Meeting notes produce decisions and actions, and an action added to tasks is confirmed from the
   server, not optimistically.
7. Every action is idempotent, so adding the same action twice does not duplicate it.

## What the brief does not tell us

- **Is a run graph ever non-linear?** Today it is linear with parallel groups; if loops appear, the
  timeline graduates to the M10 canvas rather than growing ad hoc.
- **What does branching change?** The inputs of the chosen step, and everything after it re-runs.
- **Is provenance a popover or a panel?** It follows the window rules: a panel at full width, a
  drawer below the medium breakpoint.
- **Are facts editable inline?** One row at a time, saved with its version.
- **Who owns an action extracted from a meeting?** The note names the person and the due date; the
  task is created with that owner.

## Definition of done

- [ ] A run shows its steps in order, parallel steps grouped side by side, with duration and cost
      per step.
- [ ] A failed step shows its error and its first input lines, and offers resume, replay and branch.
- [ ] Resuming does not re-execute completed steps.
- [ ] Two runs compare with same, changed, new and dropped markers and a time and cost delta.
- [ ] Every memory fact shows its source, and the provenance view quotes it and lists where it was
      used.
- [ ] A conflicting fact offers keep, replace and keep both.
- [ ] Meeting notes show a summary, decisions and actions with server-confirmed additions, and
      attributed quotes.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-not-found.svg` | Unknown page or run |

## Result (implemented)

Built in `ui/src`: `screens/Runs.tsx`, `screens/Memory.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111 kB gzip**, Runs and Memory split out |
| `npx playwright test` | **114 passed**, twice in a row |

### Bugs the tests found

1. **A partly failed run read "Failed".** The badge condition was
   `partial && status !== "failed"`, which is false precisely when a run *is* marked
   failed with a partial result — the case the design's "Partly failed" exists for.
   The condition is now just `partial`, because "Failed" suggests nothing completed.
2. **A sentence was split across text nodes.** `{n} differing key{s}` renders as
   three nodes, which is awkward for assistive technology and invisible to any
   text-based assertion. It is now one template string.
3. **Two route-ordering bugs**, the same trap as M6: Playwright matches the **most
   recently registered** route, so a broad `memories**` handler shadowed
   `memories/conflicts`, and the run detail handler shadowed `.../compare`. Specific
   routes are now registered after broad ones, and the compare pattern carries a
   wildcard for its query string.

### Not done

- Parallel steps render in order rather than bracketed side by side. The data has a
  `seq` per step but no grouping, so the "parallel group" is inferred from
  consecutive successful steps; a real group needs a step-group field.
- Meeting notes have no screen yet: the backend exposes trends and workflow runs,
  but not a per-meeting transcript endpoint for the M7 screen to read.

## Out of scope for M7

Authoring new workflows (M10). Cross-run trend analysis beyond a sparkline.
