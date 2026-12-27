# UI constraints register

**`attachments/TRANSCRIPT.md` is the source of truth.** It is a page-by-page transcription of
`Lumi_UI_Design_Document_v1.0.pdf`, and it is the only authority for what the UI must look like and
do. Every constraint below is quoted from it with a line number. `docs/ui-research-brief.md`
restates these constraints for the research agents; **where the brief and the transcript disagree,
the transcript wins**, and the brief is wrong.

How to use this file:

- A plan, a library choice or a review comment that contradicts a row here is rejected, quoting the row.
- A constraint that is **not** in the transcript is marked *derived* and can be overruled by a human.
- `scripts/check_ui_constraints.py` verifies that every transcript quote below still exists at the
  stated line. If the transcript is re-transcribed and a line moves, the check fails loudly.

---

## A. Non-negotiable, quoted from the transcript

### A1. No network beyond the local backend

| # | Constraint | Source |
| --- | --- | --- |
| A1.1 | "Requests to other hosts · none (automated test)" | `TRANSCRIPT.md:1332` |

This is a **performance/quality budget with an automated test**, not a preference. It forbids at
runtime: font CDNs, icon CDNs, analytics, crash telemetry to a remote host, polyfill services,
source maps from a third party. It does **not** forbid npm at build time, which is why every
library in `docs/ui/libraries.md` is vendored.

> The transcript also says the app is "local-first" throughout and shows `ill-offline.svg` for
> "Backend not reachable" (`TRANSCRIPT.md:1366`), so "offline" here means *the backend is down*,
> not *the internet is down* — the UI must stay usable against a dead loopback server.

### A2. Accessibility is a gate

The checklist is quoted verbatim, `TRANSCRIPT.md:1302-1308`:

| # | Constraint | Source |
| --- | --- | --- |
| A2.1 | "All text meets 4.5:1" | `:1302` |
| A2.2 | "Focus ring: 2 px teal, 3:1 against its surroundings, never removed" | `:1303` |
| A2.3 | "Targets at least 32 × 32 px (44 on touch screens)" | `:1304` |
| A2.4 | "Information never by colour alone (icon + word)" | `:1305` |
| A2.5 | "Respect \"reduce motion\"" | `:1306` |
| A2.6 | "Page works at 200% zoom" | `:1307` |
| A2.7 | "Every image has alt text or is marked decorative" | `:1308` |

Plus the per-component obligations in the "Accessibility & Keyboard" table
(`TRANSCRIPT.md:1271-1286`), which name specific ARIA roles and focus behaviour — for example
dialogs "opens on the safe action (Deny)" (`:1281`) and the workflow canvas "Steps are buttons;
links are listed in a table" (`:1285`).

### A3. The keyboard map

Quoted verbatim, `TRANSCRIPT.md:1290-1300`. Eight bindings: `Ctrl K`, `Esc`, `Enter`/`Shift+Enter`,
`Ctrl Z`/`Ctrl Shift Z`, arrows, `Tab`/`Shift+Tab`, `/`, `?`.

Every screen must honour the bindings that apply to it; no library may take them over. This is the
reason several otherwise-popular component libraries were rejected — they own the arrow keys.

### A4. Performance budgets

| # | Constraint | Source |
| --- | --- | --- |
| A4.1 | First screen under 2.5 s | `:1323` |
| A4.2 | Skeleton after 150 ms, visible at least 400 ms | `:1324` |
| A4.3 | Feedback after a click or key press within 100 ms | `:1325` |
| A4.4 | Streaming text batched, at most every 50 ms | `:1326` |
| A4.5 | Long lists windowed once a list can pass 200 rows | `:1327` |
| A4.6 | Initial JavaScript 350 KB gzip or less (other routes load on demand) | `:1328` |
| A4.7 | CLS 0.1 or less | `:1329` |
| A4.8 | INP 200 ms or less while three things run | `:1330` |
| A4.9 | Lighthouse Accessibility 95+, Best practices 95+, Performance 85+ | `:1331` |

### A5. Layout and motion values

| # | Constraint | Source |
| --- | --- | --- |
| A5.1 | Rail 218 px (1280+), 200 px (1024–1279), icon-only 64 px (below 1024) | `:71`, `:84-86` |
| A5.2 | Top bar 54 px; content padding 18 × 22, gap 16, card radius 16 | `:72-76` |
| A5.3 | Spacing on a 4 px grid; radius 6/8/10/12/16 | `:70-72` |
| A5.4 | Motion tokens: instant 80, quick 140, base 220, slow 320 ms; shimmer 1.4 s; cursor 1 s | `:110-115` |
| A5.5 | "Ease-out for things appearing, ease-in for leaving" | `:118` |
| A5.6 | Streaming text never animated per letter; appended as it arrives | `:119` |
| A5.7 | With reduce motion: shimmer and slides instant, and the cursor does not blink | `:120` |
| A5.8 | Table rows 40 px compact / 54 px normal, header 36 px; button 32/38/44 px | `:1224-1226` |

### A6. The shared-state rule

| # | Constraint | Source |
| --- | --- | --- |
| A6.1 | "Every list screen uses the same six states" — loading, empty, error, offline, no-search-results, stale | `:534` |
| A6.2 | "The skeleton has the shape of the real rows, so nothing jumps when data arrives" | `:534` |
| A6.3 | Save status is three visible outcomes: "Saved" / "Retrying 2 of 3" / "Not saved" | `:567-569` |
| A6.4 | Results use "Would do", never "Done", in dry run | `:985`, `:1012` |
| A6.5 | Errors are explained next to the field, with a next step | `:400`, `:1006` |

`docs/ui-architecture.md` turns A6 into the `ReadState` / `WriteState` / run-state unions.

---

## A7. The milestone map

| # | Constraint | Source |
| --- | --- | --- |
| A7.1 | The asset index assigns each illustration to a milestone, which is the document's own milestone map | `:1360-1372` |

What the transcript actually assigns:

| Illustration | Used by | Milestone |
| --- | --- | --- |
| `ill-empty-inbox.svg` | Chat welcome | **M1** |
| `ill-offline.svg` | Backend not reachable | **M1**, M2 |
| `ill-empty-list.svg` | Empty lists (tasks, notes, runs) | Part II, M2 |
| `ill-empty-search.svg` | No search results; no assistant fits | M2, M9 |
| `ill-error.svg` | Something failed; all models failed | M2, M5 |
| `ill-conflict.svg` | Changed elsewhere | M2 |
| `ill-no-folder.svg` | No folder allowed yet | M3 |
| `ill-success.svg` | Finished (imports, restore) | M4, M6 |
| `ill-not-found.svg` | Unknown page or run | M7, M10 |
| `ill-empty-notifications.svg` | Empty alerts and memory | M8 |
| `ill-blocked.svg` | Blocked by a rule | M8 |

**What this proves, and what it does not.** M1 owns the **Chat welcome** and **backend
unreachable**. It does *not* name the app shell, the Connect screen or Settings. Those screens carry
no illustration, so the asset index is silent on them.

**Resolution (derived, see B7):** the shell, Connect and Settings ship in M1 because nothing else
can be reached without them, and because `:1272` ("built in from the first milestone, not added at
the end") and `:1273` ("in from the first milestone") set the tone that foundations land first. This
is an inference, not a quote. If it is wrong, the shell moves to its own milestone and M1 is only
the two screens the index names.

---

## B. Derived constraints (not in the transcript — overrulable)

These came from `docs/API.md`, the backend plans, or engineering judgement. They are listed
separately so nobody mistakes them for design requirements.

| # | Derived constraint | Where from | Can a human overrule? |
| --- | --- | --- | --- |
| B1 | Bearer token in session storage, never in the URL | transcript shows the field (`:389`) but the storage rule is ours | Yes, but not to put it in a URL |
| B2 | Localhost only, no CORS, no multi-user | `docs/API.md` | No — backend enforces it |
| B3 | `ETag`/`If-Match`/`Idempotency-Key` drive the conflict and retry states | `docs/API.md:74-84` | No — backend contract |
| B4 | WCAG AA 4.5:1 is checked with a scripted contrast test | engineering practice | Yes |
| B5 | Initial JS measured on the shell route only; chart and canvas chunks are lazy | interpretation of "other routes load on demand" (`:1329`) | Yes, if a human reads `:1329` differently |
| B6 | Virtualise past 200 rows even though the doc says the list is "built by hand" | `:1328` plus `:289` | Yes — see `libraries.md` open decision 5 |
| B7 | The app shell, Connect and Settings ship in M1 | inference from A7.1 plus `:1272`; the index names only Chat welcome and offline for M1 | Yes |

---

## C. Conflicts found while researching

Recorded because a future reader will hit them again.

1. **"Windowed list is built by hand; no table or virtual-list library" (`:289`)** versus the
   general licence to use libraries. Read as *the document describing the concept*, not a ban:
   the same document says for the workflow canvas "a library may draw the canvas; the logic …
   are the app's own" (`:340`). Open decision in `libraries.md`.
2. **"No requests to other hosts" (`:1332`)** versus the crash-report screen, which says an opt-in
   report "would contain" error type and app version (`:1172`). Resolved as **local-only storage**:
   the report is written to the data directory, never sent. If the real product sends it, this
   constraint needs a written exception.
3. **"One font" (`:69`)** with no family named. Not resolvable from the transcript; needs the brand
   owner. Interim is a vendored geometric sans.
4. **The final PDF page is unreadable** (`:1528`). If it carried requirements, they are missing from
   this register. A re-shoot is the only fix.
