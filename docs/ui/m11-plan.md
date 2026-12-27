# UI M11 - Dark theme, accessibility and performance: plan

**Scope.** M11 is the quality milestone. It adds the dark theme the design redlines, then holds the
whole application to the accessibility checklist and the performance budgets that were treated as
gates all along. Nothing new is invented here; everything already built must pass.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Accessibility is treated as a final audit and cannot be fixed in time | High | High | The gates run in CI from M1; M11 only closes what slipped, and the checklist is a test file, not a document |
| The dark theme passes on paper and fails on a real display | Medium | Medium | Contrast is computed from the tokens against the composited surface, not against the base background |
| Low-opacity tints over each other drop text below 4.5:1 | Medium | High | Tinted surfaces are tested composited, and status text uses solid tokens rather than tints |
| The initial bundle has crept past 350 KB | Medium | Medium | Size is checked per route in CI; the chart and canvas routes are split |
| A visual regression suite is noisy and gets ignored | Medium | Medium | Screenshots run in one pinned container and cover states, not every screen |
| Reduced motion is honoured in new code but not old | Medium | Medium | One motion hook is the only way to animate; a lint rule forbids raw transitions on animated elements |
| The font is chosen late and never vendored | Medium | Medium | The font is a milestone deliverable, self-hosted, with a fallback stack that works before it loads |

## Assumptions

1. Tokens in `ui/assets/tokens/tokens.css` are the only source of colour, spacing, radius, type and
   motion; no component hard-codes a value.
2. Light, dark and system are the three theme choices, and the choice applies before first paint.
3. The accessibility checklist from the design document is the acceptance test, not a guide.
4. The performance budgets are measured on the shell route with the chart and canvas routes split.
5. Motion is expressed through the six documented durations and two easings.
6. Inter is vendored locally as `.woff2`, and the app is usable before it loads.
7. Automated accessibility checks catch some violations; a manual pass covers keyboard and screen
   reader.

## What the brief does not tell us

- **Which font?** Resolved: **Inter**, vendored. The logo lockup keeps Montserrat because it is a
  brand asset rather than UI type.
- **Does the dark theme change the layout?** No; only colour and the meaning-preserving status tones.
- **Is a motion library needed?** Six durations and two easings may be CSS alone; a library is added
  only if it earns its bytes.
- **What is the minimum supported webview?** Whatever the browser target is; the answer sets which
  platform features can be relied on without a polyfill.
- **Is the final design page relevant?** It is unreadable in the transcription; if it carried
  requirements, this milestone is incomplete until it is re-shot.

## Definition of done

- [ ] Every screen renders in light and dark with no colour-only meaning and with contrast measured
      on composited surfaces.
- [ ] The theme applies before first paint with no flash, including on a cold start.
- [ ] The accessibility checklist passes as automated tests: contrast, focus ring, target size,
      reduced motion, zoom, alt text.
- [ ] A keyboard-only pass completes every primary task without a mouse.
- [ ] A screen-reader pass completes the primary task on every list and form screen.
- [ ] The shell route is within 350 KB gzip, first screen under 2.5 s, CLS at most 0.1, INP at most
      200 ms.
- [ ] The font is vendored and the app renders correctly before it loads.
- [ ] Reduced motion disables shimmer, slides, the cursor blink and canvas panning.
- [ ] Visual regression covers each shared state at least once.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

The transcript assigns **no illustration** to M11. This milestone accounts for the
**Asset Index** page (`TRANSCRIPT.md:1351-1372`) by verifying that every illustration
listed there exists in `ui/assets/illustrations/` or is recorded as missing, and that
each is rendered by the milestone the index names.

## Result (implemented)

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **108.16 kB gzip**, budget 350 |
| `npx playwright test` | **236 passed** |

### The gates are tests, not prose

`scripts/check-budget.mjs` reads the built bundle and fails when the initial chunk
exceeds 350 kB gzip or when a resource is loaded from another host.
`tests/gates.spec.ts` runs it, and adds:

- nothing is fetched from a host other than `127.0.0.1`
- the font is self-hosted and actually applies (`document.fonts.check`)
- the theme is set before first paint, with no flash
- `prefers-reduced-motion` collapses every animation
- 200% zoom produces no horizontal overflow
- every interactive element keeps its focus ring

### Font

**Inter**, vendored as one variable `.woff2` (344 kB, one request, licence file
alongside). The first budget run failed on `https://react.dev`, which turned out to
be a string inside React's error formatter, not a request — the gate now checks only
things that actually load: `<script src>`, `<link href>`, `url()` and absolute
`import()`.

### Layout audit (added at the owner's request)

`tests/layout.spec.ts` measures the real DOM: **17 screens × 4 widths = 68 checks**,
each asserting no two blocks overlap, nothing overflows horizontally, and the page
does not scroll sideways.

It found a genuine accessibility bug: below 1024 px the rail hides its labels, and
the `::before` bullet was being included in the accessible name, so the button read
**"◉ Chat"** rather than "Chat". The marker is now presentational
(`content: "•" / ""`), and the name is clean at every width.

### Diagram completeness (added at the owner's request)

`tests/diagrams.spec.ts` checks that each graph matches the nodes the backend runs,
that every edge points at an existing node, that every node is reachable from a
start and can reach the end, and that the canvas draws **every** node and edge while
the same graph is readable as a table and as buttons.

## Out of scope for M11

New screens. New features. Localisation.
