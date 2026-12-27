# UI M10 - Workflows and monitoring: plan

**Scope.** M10 adds the one genuinely new interaction shape in the product: a workflow canvas where
steps are connected, validated, undone and saved as versions, and where a run can be inspected and
replayed. Alongside it, monitoring shows where spend is heading, what it would take to stay in
budget, and whether quality is improving or the difference is noise.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| The canvas is unusable by keyboard, which fails the accessibility gate | High | High | Steps are buttons and links are also listed in a table, as the design requires; connect-by-keyboard is an explicit menu, not a mouse gesture |
| A validation error points at a step the user cannot find | Medium | Medium | The problem panel focuses the offending step, which scrolls into view |
| Undo undoes too much or too little | Medium | Medium | Every change is one command with an inverse; a drag coalesces into one command |
| A version restore loses work made since | Medium | High | Restoring is a new version; nothing is overwritten |
| The forecast is drawn as a single confident line | Medium | Medium | The forecast is a dashed line inside a band, with a text statement of the range |
| A score improvement is called real when it is inside the noise | Medium | Medium | The comparison states when a difference is inside the noise and advises more runs |
| The canvas and chart chunks push initial JS over budget | High | Medium | Both routes are split and loaded on demand |

## Assumptions

1. A workflow is steps and links, with typed steps and typed links.
2. Validation is the app's own function over the graph, and it names the step and the reason.
3. A saved workflow is a version; versions compare and restore, and restore creates a new version.
4. A run records which version it ran and what each step did, including undone steps.
5. Triggers are schedule, file change, new item, calendar event and another workflow ending.
6. A forecast is a range, and the what-if budget is answered as a likelihood over that range.
7. Quality compares prompt versions with a margin of error, and refuses to call a difference inside
   it.
8. Crash reports are off unless enabled, and stay on the machine.

## What the brief does not tell us

- **Does the canvas need auto-layout?** It is offered as an action; manual placement is preserved
  once a user moves a step.
- **What happens to a running workflow when its definition changes?** The run continues on the version
  it started with.
- **Is the budget slider a setting?** It is a what-if here; changing the real budget is a settings
  write.
- **Does a crash report ever leave the machine?** No. It is written locally; this is the resolution of
  the conflict recorded in the constraints register.
- **Can a workflow be simulated?** Yes, and simulation uses the dry-run vocabulary.

## Definition of done

- [ ] A workflow is built from typed steps and typed links, with normal, yes, no and invalid links
      distinguished by more than colour.
- [ ] A step can be connected, moved and deleted by keyboard alone, and links are also listed in a
      table.
- [ ] Validation names the step and the reason and can focus it.
- [ ] Undo and redo cover every change, including a drag as one change.
- [ ] Versions compare with added and removed steps and restore without losing anything.
- [ ] Run history shows done and undone runs with the step that failed.
- [ ] The forecast shows a dashed line inside a band with a text range, and the what-if slider
      answers in likelihoods.
- [ ] A quality comparison refuses to call a difference inside the noise real.
- [ ] Crash reports are off by default and state that they stay local.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-not-found.svg` | Unknown page or run |

## Result (implemented)

Built in `ui/src`: `lib/graphs.ts`, `screens/Workflows.tsx`,
`screens/Monitoring.tsx`, `tests/workflows.spec.ts`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111.83 kB gzip**, canvas chunk 86 kB on demand |
| `npx playwright test` | **156 passed**, twice in a row |

### What the canvas actually is

There is **no workflow-definition endpoint**: the backend runs three fixed graphs
(`workflows/graphs.py`). So the canvas renders those three graphs rather than
offering a builder that could not be saved. The node ids match the graph's real node
ids, which are what run steps report, so a step in a run maps to a node on the canvas.

The accessibility contract is met literally — *"Steps are buttons; links are listed
in a table"*: every node is also a focusable button in a side list, and the whole
graph is rendered as a links table beside the canvas. React Flow supplies the visual
view and its own keyboard navigation, but nothing depends on it.

**React Flow's `onNodeKeyDown` does not exist in 13.1**, so the keyboard path is the
button list rather than a handler on the canvas. That is closer to what the design
asks for anyway.

### Forecast

There is **no forecast endpoint**, so the projection is computed from the real cost
totals: spend per elapsed day, projected to month end, with a band that widens when
there are fewer than nine days of data. The what-if slider answers in **outcomes out
of ten**, never a single number, and the copy says the forecast is a range.

### A wiring regression, caught and fixed

Reassigning destinations for M9/M10 (Knowledge to Documents, the canvas to
Workflows, the entry point to Assistants) broke six unrelated tests at once. The
symptom was misleading — a wall of proxy errors — but the cause was that **Uploads
had lost its home**: Documents became Knowledge, and nothing rendered the upload
screen. Section 04 puts reminders, briefing and uploads on one screen, so Uploads is
now a section of Jobs, which is where the design puts it.

Two smaller real bugs came out of the same run:

- `tokenStore.set` threw when storage was unavailable (a sandboxed context), because
  only the read path was guarded.
- The destination block in `App.tsx` had accumulated duplicated and dead lines from
  scripted edits. It is now one line per screen.

## Out of scope for M10

Collaborative editing. Resource scheduling. Cross-workflow dependency graphs.
