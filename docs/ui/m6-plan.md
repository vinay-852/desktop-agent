# UI M6 - Knowledge and retrieval quality: plan

**Scope.** M6 makes the knowledge base legible: which folders are indexed, how far an index run has
got, what could not be read and why, where two documents disagree, and whether retrieval is getting
better or worse. It is the first screen where the product admits uncertainty rather than hiding it.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A resumable index run is presented as a fresh start, so the user thinks work was lost | Medium | Medium | The interrupted-and-resumed state is a first-class banner naming the file it restarted from |
| A contradiction is auto-resolved, hiding a disagreement | Medium | High | The UI shows both sources side by side and never picks one; the verdict buttons are explicit actions |
| A citation is a hover-only tooltip and is unreachable by keyboard | Medium | High | The citation popover opens on focus as well as hover, and its content is reachable by Tab |
| The folder picker returns a handle the backend cannot index | Medium | High | There is no native shell, so the picker is a **validated text field for an absolute path**, checked against `/api/v1/workspaces` before it is accepted. A path, not a handle, is the contract. |
| Progress is announced on every tick and floods assistive technology | Medium | Medium | Announce at most once per second, and announce completion and failure |
| A "could not read" list is buried, so a silently skipped file goes unnoticed | Medium | Medium | The count is on the card and the list expands in place with each file's reason |

## Assumptions

1. Indexing, repair and evaluation are jobs and use the shared running states.
2. A skipped file is recorded with a reason, and the reason is shown verbatim.
3. A contradiction is a pair of quoted passages with source, date and the conflicting value.
4. Resolving a contradiction is a write with a version, so a stale resolution conflicts.
5. Quality is a score per run with a delta, over a question set the user owns.
6. Every citation resolves to a source document and a location.
7. The allowed-folders rule from M3 governs what can be indexed.
8. Because the app runs in a browser, a folder is named by typing an absolute path; the UI validates
   it against the workspace list and explains a refusal rather than silently rejecting it.

## What the brief does not tell us

- **Is an unresolved contradiction a blocker?** No; it is information. The user may ignore it, and
  ignoring is recorded.
- **Does repair rebuild everything?** It rebuilds what is damaged; the UI shows the same progress
  vocabulary as indexing.
- **Can a resolved contradiction be reopened?** Yes, from the history, which is the same restore
  pattern as notes.
- **Are the two source panes resizable?** They are in M6 because the quoted passages vary in length,
  and the same splitter is reused by run comparison in M7.
- **Is the question set editable here?** It is run here; editing it belongs with settings.

## Definition of done

- [ ] Each indexed folder shows up to date, indexing, or needs repair, and offers re-index or repair.
- [ ] An interrupted run shows the resumed banner naming the restart point.
- [ ] The last-run summary counts changed, unchanged and unreadable, and the unreadable list expands
      with a reason per file.
- [ ] A contradiction shows both sources, their dates and the conflicting values, with explicit
      verdict actions and no automatic choice.
- [ ] A citation is reachable by hover, focus and touch, and its source can be opened.
- [ ] The quality chart has labelled axes and a text summary, and the question set shows found and
      not-found as icon plus word.
- [ ] All M6 screens use the shared six states and write phases.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-success.svg` | Finished (imports, restore) |

## Result (implemented)

Built in `ui/src`: `screens/Knowledge.tsx`, `components/SourceChip.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111 kB gzip**, Knowledge chunk 19.73 kB on demand |
| `npx playwright test` | **105 passed**, twice in a row |

### Libraries used

- **`react-resizable-panels`** for the two source panes. Its v5 API renamed the
  exports (`Group`/`Panel`/`Separator`), and the resize handle is keyboard-operable,
  which the design's keyboard map requires.
- Citations are a bespoke `SourceChip`: the popover opens on hover **and** focus
  **and** click, because a hover-only citation is unreachable by keyboard. Radix's
  `HoverCard` documents that its content is ignored by screen readers, which is why
  this is not one.

### Bugs and traps found

1. **A previously green test became flaky.** `the queue can be paused` passed,
   failed, then passed again across runs. Playwright matches the **most recently
   registered** route, so the broad `queue**` handler was shadowing `queue/pause`
   depending on registration order. The routes are now ordered deliberately and the
   test has passed four consecutive runs.
2. **Two selectors matched twice by design.** The chart summary is rendered twice on
   purpose — a visible caption and a visually hidden copy for assistive technology —
   so a bare text locator is ambiguous. Tests now scope to the caption.

### Not done

- The knowledge screen is reached through the **Assistants** rail item, because the
  design's rail has no Knowledge destination. That is a placeholder and should move
  once M9 gives Assistants its own content.
- The contradiction view shows the first open contradiction; a list of all of them
  with selection is a small addition.

## Out of scope for M6

Editing indexed documents. Multi-folder merge strategies. Semantic search tuning UI.
