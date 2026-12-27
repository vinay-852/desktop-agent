# UI M5 - Models, cost and safe output: plan

**Scope.** M5 shows where the money goes and what the model is allowed to say. It adds the models
table with prices and a fallback order, the cost page that attributes every message to a model and
explains each failed attempt, the assistant answer with safe text and per-message cost, and the first
charts in the product.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Model output is rendered as trusted HTML because markdown "looks fine" in development | Low | High | Render to React elements only; raw HTML stays disabled; a test feeds a document containing an event-handler attribute and asserts nothing executes |
| A chart library consumes a third of the JS budget on its own | High | Medium | The chart route is split; the cost page loads the chart chunk on demand; sparklines and range bars are hand-drawn SVG |
| Cost is formatted with two decimals and shows `$0.00` for a real charge | Medium | Medium | Currency formatting uses up to four decimals for per-message values; a test covers `$0.004` |
| Charts carry meaning only through colour | Medium | Medium | Every chart has a title, labelled axes and a text summary, and the forecast is distinguished by dash as well as tone |
| A fallback is invisible, so the user thinks the cheaper model answered | Medium | Medium | The attempt list is shown with each model, its time and its outcome, and the reason for the fallback |
| Making an unhealthy model the default fails with no explanation | Medium | Medium | The failure dialog lists exactly what was checked, with a retry |

## Assumptions

1. A message records which model answered, the tokens, the cost, and any failed attempts before it.
2. A failed attempt records its model, its outcome and how long it waited.
3. When every model fails, the message is kept and can be sent again; nothing was changed.
4. The default model is chosen after a health check, and a failure leaves the previous default in
   place.
5. The fallback order is an ordered list of models with the trigger for each step.
6. Charts show ranges, not false precision; a forecast is a dashed line inside a band.
7. Safe text allows headings, lists, tables, bold and inline code, and blocks everything else.
8. A blocked link renders as a chip explaining that this kind of link is not allowed.

## What the brief does not tell us

- **Is the fallback list reorderable by drag?** The design shows an ordered list. Up and down buttons
  satisfy the requirement and the keyboard map without a drag library; drag can come later.
- **How many decimals does cost need?** Up to four for a single message, two for aggregates.
- **Is syntax highlighting wanted in code blocks?** The design says code is shown as text and never
  run; plain monospace is the safe reading, highlighting is optional.
- **Does the cost page page its message list?** It shows the most recent messages with a link to the
  full list, which is M2's table.
- **What is a "likely range" on the quality bar?** A low and high score around the point estimate,
  supplied by the backend.

## Definition of done

- [ ] The models table shows provider, model, input and output price, context size, role and status,
      with no colour-only status.
- [ ] The fallback order is visible, editable and persisted, and a failed default change explains
      what was checked.
- [ ] The cost page attributes each message to a model and a price, and lists failed attempts with
      their reason.
- [ ] The exhausted-models panel offers a single retry and states that nothing was changed.
- [ ] Assistant answers render safe markdown with a copyable code block and a blocked-link chip.
- [ ] Every chart has a title, labelled axes and a text summary; the forecast is dashed and banded.
- [ ] Per-message cost renders to four decimals where the value needs it.
- [ ] The chart route is split and the initial bundle stays inside budget.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-error.svg` | Something failed; all models failed |

## Result (implemented)

Built in `ui/src`: `components/SafeMarkdown.tsx`, `components/ChartFigure.tsx`,
`screens/Models.tsx`, `screens/Cost.tsx`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111.12 kB gzip**, Chat chunk 52.44 kB on demand |
| `npx playwright test` | **95 passed** (M1–M5) |

### Libraries used

- **`react-markdown` + `remark-gfm` + `rehype-sanitize`** render model output to
  React elements, never to HTML. The schema is tightened further: `img`, `style`,
  `script`, `iframe`, `object`, `embed` and `form` are removed outright.
- Charts are hand-drawn SVG. The shapes are one line and one range bar, and no
  chart library draws the "dot inside a likely range" idiom natively — pulling in
  Recharts for two marks would have cost more than it saved.

### The security test

`tests/safetext.spec.ts` sends a real hostile reply through the real renderer: an
`<img onerror>`, a `<script>`, and a `javascript:` link. It asserts that
`window.__pwned` is never set, that no `<img>` survives, that the bad link becomes a
blocked chip, and that a safe link stays a link.

### Bundle finding

Adding the markdown renderer pushed the initial bundle from 122 kB to **174 kB**
gzip — inside the 350 kB budget, but a third of it. Routes are now lazy-loaded, so
the initial bundle is back to **111 kB** and the renderer loads only with Chat.

### Bugs the tests found

1. **A disabled model could not show "No key"**, because the status check tested
   `!enabled` first. That is correct behaviour — "Disabled" is the more useful word
   — but the test had assumed otherwise. The test was wrong, not the code, and is
   recorded here so the wording is a deliberate choice rather than an accident.

### Not done

- The fallback order is displayed, not editable: reordering is a settings write and
  `PATCH /api/v1/models/{name}` covers enablement, not order.
- Per-day cost history needs `GET /costs` bucketed by day; the API returns totals and
  per-model sums, so the chart shows cost by model rather than over time.

## Out of scope for M5

Forecast and what-if budgeting (M10). Knowledge citations (M6). Streaming (M4).
