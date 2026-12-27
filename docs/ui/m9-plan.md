# UI M9 - Entry point, assistants and tools: plan

**Scope.** M9 gives the assistant a front door and a boundary. One box takes any request, routes it
to one or more assistants, and explains why. It lets the user own assistants, plug-ins and outside
tools, each stating its permissions up front. It produces things the user reviews rather than things
the app does: a presentation rendered in isolation and an email that is only ever a draft.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A generated page is rendered in the main document and can read the app's data | Low | High | It renders in a sandboxed frame without same-origin, so it is a different origin with no access to storage or the API |
| Routing looks authoritative but is wrong, and the user cannot correct it | Medium | Medium | The routing card states the reason per assistant and offers a correction, which the app learns from |
| "No assistant fits" is shown as an error rather than a normal outcome | Medium | Medium | It is the empty state, with two constructive actions |
| A permission is only visible in a settings screen, not where it matters | Medium | High | Each assistant, plug-in and tool shows its permission and its state on its own row |
| A draft is mistaken for a sent email | Low | High | The panel says nothing is sent from here, and the API has no send action at all |
| Clipboard copy silently fails in an embedded webview | Medium | Low | A textarea fallback and a confirmation when the copy succeeds |

## Assumptions

1. Routing returns one or more assistants, each with a reason, or a no-match outcome.
2. A correction is a user action that can be remembered.
3. Assistants, plug-ins and tools each have a permission set and an on/off state.
4. A plug-in runs inside its own folder and is subject to the same rules as assistants.
5. A generated presentation is static HTML rendered in isolation.
6. An email is a draft with copy, edit and regenerate, and no send.
7. Scope chips narrow what the chat considers; they are a segmented control, not four buttons.

## What the brief does not tell us

- **Does the routing response stream?** If routing is one round trip and the answer streams after,
  the routing card and the stream are separate states; if they are combined, the card renders from
  the first event.
- **What is learned from a correction?** That this phrasing belongs to another assistant; it is a
  preference, not a rule.
- **Can a user author an assistant here?** They can create one; the form is a name, a tool set and a
  permission scope.
- **Is the sandbox allowed to run scripts?** Only if the generated page needs its own interaction, and
  never with same-origin.
- **What does "Connect" do for an outside tool?** It configures and tests the connection; a failure
  reads as failed, not as connected.

## Definition of done

- [ ] A request shows which assistants took it and why, with a correction path.
- [ ] A request that fits nothing shows the no-match state with create-an-assistant and add-a-tool.
- [ ] Each assistant, plug-in and tool shows its permissions and can be switched off in one action.
- [ ] A blocked tool states the rule that blocked it.
- [ ] A generated presentation renders in a frame with no same-origin access, and can be downloaded.
- [ ] An email draft can be copied, edited and regenerated, and offers no send.
- [ ] Scope chips are keyboard-navigable and behave as one control.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-empty-search.svg` | No search results; no assistant fits |

## Result (implemented)

Built in `ui/src`: `lib/routing.ts`, `screens/EntryPoint.tsx`,
`components/SandboxedFrame.tsx`, `tests/sandbox.spec.ts`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111.83 kB gzip** |
| `npx playwright test` | **140 passed** |

### The sandbox is the milestone's real subject

A generated page runs in an `iframe` with a bare `sandbox` attribute: no
`allow-same-origin`, so it is a unique opaque origin. `allow-scripts` is added only
for interactive pages and **never** with `allow-same-origin`, which would let the
frame remove its own sandbox. A CSP on the framed document blocks `connect-src`, so
it cannot reach the network even when it runs.

`tests/sandbox.spec.ts` proves this rather than asserting it:

- reading the frame's window from the parent throws **SecurityError**
- a script inside cannot read the parent's `sessionStorage` token
- a static frame runs no script at all
- the attribute never contains the dangerous pair

The first version of these tests **failed because the boundary worked**: they tried
to read a cross-origin frame's property, and the browser refused. The assertions now
expect the refusal.

### Routing is explained, not hidden

There is no router endpoint: the backend exposes a catalogue and a per-assistant
message call. `lib/routing.ts` matches the message against a small signal table,
returns **at most two** assistants, and each carries the phrase that triggered it.
The card offers "Send to a different assistant", and a request nothing matches falls
back to general chat *saying so* rather than pretending.

### Not done

- Assistant on/off switches are local state. There is no endpoint that enables or
  disables an assistant, so the switch is honest about being a UI preference rather
  than pretending to persist.
- Plug-in and outside-tool (MCP) lists have no backend surface at all; only the
  built-in catalogue is real.
- The presentation is a fixed sample rather than a workflow run: `POST
  /workflows/presentation/runs` exists, but wiring its output into the frame needs
  the run's artifact, which the run detail does not yet return.

## Out of scope for M9

Authoring new plug-ins in the UI. Multi-user sharing of assistants.
