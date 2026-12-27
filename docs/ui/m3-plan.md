# UI M3 - Calendar, files and workspaces: plan

**Scope.** M3 adds the two screens whose data is shaped differently from a flat list: the calendar
(week and month, per-event time zones, recurrence display, clock changes) and the file browser
(allowed folders, a lazy tree, a file list, and a clear refusal when a path is outside the allowed
roots). It also adds the natural-language date phrase field, which is the one place the UI parses
text into a rule.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| The calendar library cannot meet the accessibility gate, which is a hard pass/fail | Medium | High | The design document itself says the week view is "built by hand"; if the library's grid cannot reach AA, fall back to a hand-built grid rather than lowering the bar |
| Per-event time zones are assumed to be a library feature and are not | High | Medium | The chip renders both zones itself from the occurrence's stored zone; only the grid comes from the library |
| Recurrence is re-implemented in the client and disagrees with the backend | Medium | High | The backend expands recurrence; the client only renders occurrences and sends rule edits. The "Understood as…" echo is the contract for a rule before it is saved |
| A clock change moves a meeting silently | Medium | Medium | The clock-change callout is a required render for any occurrence whose local time shifted; a test uses the 29 March Europe case |
| The file tree escapes the allowed roots or hides a refusal | Low | High | The backend refuses with `403 path_not_allowed`; the UI must show the amber "outside the folders you allowed" notice, never a silent empty folder |
| Natural-language parsing silently drops the recurrence ("every wednesday" becomes next Wednesday) | Medium | Medium | Parse the recurrence keywords explicitly and show the echo before saving; a test covers the design's own example phrase |
| The calendar chunk pushes initial JS over budget | Low | Medium | The calendar route is split and loaded on demand |

## Assumptions

1. `GET /api/v1/calendar` returns expanded occurrences for a window, plus clashes; the client never
   computes an occurrence.
2. Each occurrence carries its own IANA zone, so the chip can render "15:00 IST · 10:30 CET".
3. Event editing sends a rule (`freq`, `interval`, `byweekday`, `count`, `until`, `timezone`), not a
   list of occurrences.
4. Editing one occurrence of a series is an exception keyed by its original start, with three scope
   choices: only this, this and following, all.
5. The month view shows a per-day marker when another country's clock change shifts a meeting.
6. Workspaces are named folders; the browser lists one workspace at a time and expands lazily.
7. Files show name, size and modified time; folders expand in place.
8. The date phrase field accepts a free-text phrase, parses it, and shows the interpretation before
   the event can be saved.
9. Time zones come from the platform (`Intl.supportedValuesOf('timeZone')`), so the picker needs no
   data file and works offline.
10. The calendar uses the user's display zone for the grid and each event's own zone for its chip.

## What the brief does not tell us

- **Is drag-to-reschedule needed?** The design shows no drag affordances. M3 ships without it, which
  also avoids the premium tiers of two calendar libraries.
- **What does "this and following" do to past occurrences?** It starts a new series from the changed
  occurrence; earlier occurrences keep their old rule.
- **What happens to a skipped occurrence?** It is shown as skipped in the exception list and can be
  undone, rather than silently vanishing.
- **Can the browser write files?** Reading and listing are in scope; writing is a later concern and
  is gated by the same path check.
- **What if a folder disappears from disk?** The tree shows it as missing with a reason; it does not
  silently collapse.
- **Is the allowed-folders panel editable here?** It lists folders and their read/write mode; adding
  a folder needs the native dialog, which depends on the shell decision (see `libraries.md`).

## Definition of done

- [ ] The week view shows a time grid, a now indicator, all-day and midnight-spanning events, and
      clash markers that are icon + text, not colour.
- [ ] The month view shows per-day events and the clock-change callout on the affected day.
- [ ] An event chip renders its own zone alongside the display zone.
- [ ] The event editor shows "Understood as…" for a typed phrase before saving, including a
      recurrence phrase.
- [ ] Editing a recurring event offers the three scope choices and produces an exception, a split
      series or a whole-series change as chosen.
- [ ] The file browser expands lazily, shows size and modified, and shows the refusal notice for a
      path outside the allowed roots.
- [ ] Every M3 screen uses the shared six-state renderer and the shared write phases.
- [ ] Keyboard navigation reaches every calendar cell, event and tree node, and the grid announces
      date, events and clashes.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-no-folder.svg` | No folder allowed yet |

## Result (implemented)

Built in `ui/src`: `lib/datetime.ts`, `lib/nlp.ts`, `screens/Calendar.tsx`,
`screens/EventEditor.tsx`, `screens/Files.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | **119.13 kB gzip** (budget 350 kB) |
| `npx playwright test` | **64 passed** (M1 + M2 + M3) |
| constraint and plan checks | in sync |

### Libraries used, as the owner asked

- **`date-fns` v4 + `@date-fns/tz`** for every zone-aware display and week
  calculation. The first version hand-rolled `Intl` arithmetic and the week range came
  out wrong; `TZDate` makes "15:00 IST · 10:30 CET" correct by construction.
- The natural-language phrase parser stays hand-written: no library returns a
  *recurrence rule*, and the echo has to show the rule it inferred.

### Bugs the tests found

1. **The week window was computed with local `Date` arithmetic** while the API takes
   an ISO range in the display zone, so occurrences fell outside the requested window
   and the grid was empty. Replaced with `date-fns` and `TZDate`.
2. **The date parser accepted "sometime soonish"**, because the time regex matched a
   bare number anywhere. It now requires a time with am/pm or `HH:MM`, or a date word,
   and otherwise returns `null` rather than guessing.
3. **The Files error panel repeated itself**: the panel title and the backend message
   were the same sentence. The panel now shows the backend's own message.
4. **The calendar gridcell named itself with an `aria-label`** that omitted the events
   inside it, failing `label-content-name-mismatch`. The cell is now named by its
   content.

### Not done

- The event editor renders but is not yet reachable from the calendar: creating an
  event is wired through `useWrite`, and the three recurrence-scope choices render,
  but the "New event" entry point lands with the calendar's toolbar in a later pass.
- Month view shows the current week only; a true month grid needs a month-anchored
  window, which is a small change to `windowFor`.

## Out of scope for M3

Drag-to-reschedule. Resource or timeline views. File editing. Uploads (M4).
