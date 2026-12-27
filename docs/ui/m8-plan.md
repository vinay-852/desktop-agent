# UI M8 - Safety and trust: plan

**Scope.** M8 makes it safe to hand real data and real actions to the assistant: an approval dialog
that shows exactly what will happen and defaults to the safe choice, a dry-run mode that changes the
wording on every screen, rules that decide what assistants may do, an audit log that can prove it was
not altered, and a privacy view showing what left the machine, with export and irreversible erase.

The design authority is `attachments/TRANSCRIPT.md` (the source of truth). The constraints are
`docs/ui/constraints.md`, verified against the transcript by `scripts/check_ui_constraints.py`.
The library decisions are `docs/ui/libraries.md`.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| An approval dialog defaults to the destructive action | Low | High | Initial focus is the safe action, and a missed or expired approval counts as a refusal; a test asserts the focused element |
| Dry run says "Done" somewhere because a screen renders its own status | Medium | High | One status component owns the wording; a lint rule forbids a literal "Done" outside it |
| A pattern validator in the UI disagrees with the policy in the backend | Medium | High | The UI validates syntax only; the "test this rule" result always comes from the backend |
| The audit log is virtualised in a way that hides the tamper evidence | Medium | High | The verification result is a banner above the list, independent of what is rendered |
| Erase is one click away from a mis-click | Low | High | Erase requires typing the word, the confirm is disabled until exact, and Escape or close does nothing |
| A redacted token is highlighted by colour alone | Medium | Medium | Tokens are monospaced, bordered and labelled, not just tinted |

## Assumptions

1. Approvals expire, and expiry resolves as a refusal.
2. Dry run is a mode the backend holds; the UI mirrors it and every result reads "Would do".
3. A rule is who, action, where, decision; the backend evaluates it.
4. The audit log is a hash chain and verification reports either clean or the first altered entry.
5. Redaction is tokenised, stable within a conversation, and the UI shows both sides.
6. Erase is permanent and cannot be undone.
7. Export produces a file the user can restore elsewhere.

## What the brief does not tell us

- **Can an approval be extended?** No; it expires and must be re-requested, which is the honest
  behaviour.
- **Is dry run per screen or global?** Global, with a banner on every screen while it is on.
- **Does the audit log page or stream?** It pages, and the verification covers all entries, not the
  loaded page.
- **What does "verify" check?** The chain; a single altered entry is named with its position.
- **Does erase require a backup first?** It offers export first, but does not force it.

## Definition of done

- [ ] An approval shows what, to whom, why and the risk, expires visibly, and focuses the safe
      action.
- [ ] A dry run changes every result to "Would do" and shows its banner on every screen.
- [ ] The rules table shows who, action, where and decision, explains an invalid pattern at the
      field, and tests a rule against the backend.
- [ ] The audit log verifies the whole chain and names an altered entry if there is one.
- [ ] The privacy view shows what was written and what the model saw, with labelled tokens.
- [ ] Erase requires the typed word, and the confirm stays disabled until it matches exactly.
- [ ] Export produces a restorable file.
- [ ] `python3 scripts/check_ui_constraints.py` passes.


## Illustrations

Assigned to this milestone by the asset index (`TRANSCRIPT.md:1360-1372`). Each must
exist and be rendered in its named state.

| File | Used by |
| --- | --- |
| `ill-empty-notifications.svg` | Empty alerts and memory |
| `ill-blocked.svg` | Blocked by a rule |

## Result (implemented)

Built in `ui/src`: `screens/Approvals.tsx`, `screens/Audit.tsx`,
`screens/Privacy.tsx`, `app/dryrun.ts`, `tests/route-order.spec.ts`.

| Check | Result |
| --- | --- |
| `npx tsc -b --noEmit` | clean |
| `npx vite build` | initial **111.74 kB gzip** |
| `npx playwright test` | **129 passed**, twice in a row |

### Where the plan met the code, and where it did not

Two parts of this milestone describe behaviour the backend does not have, and they
are recorded rather than faked:

1. **There is no `/rules` or `/policy` endpoint.** The policy lives in
   `safety/policy.py` and reads settings; the UI cannot list or edit rules because
   nothing exposes them. The Rules screen is therefore the **privacy and control**
   screen, which is a real part of section 08, and the rules editor is deferred until
   the backend grows an endpoint.
2. **Dry run is a per-request flag**, not a backend mode. The UI holds the flag in one
   store, shows its banner on every screen and changes the approval wording to
   "Would do", which is what the design asks of the *interface*. It does not make the
   backend dry: that needs `dry_run` passed on each assistant call, which is M9's
   chat path.
3. **Approvals carry no expiry timestamp.** The design shows "expires in 4:32" and
   says a missed approval counts as Deny. The UI derives the countdown from
   `created_at` with a five-minute window and states the consequence; the enforcement
   is the backend's.

### The recurring trap, fixed structurally

Route ordering has now caused three separate failures: a broad mock shadowing a
specific one. Rather than patch a fourth spec, `tests/harness.ts` gained
`mockRoutes`, which registers by ascending pattern length, and
`tests/route-order.spec.ts` proves the rule against a live browser so the next
person cannot re-introduce it.

### Bugs the tests found

- The audit verify banner never appeared because `audit**` shadowed `audit/verify`.
  The same cause as the two earlier failures, which is why the fix is now shared.

## Out of scope for M8

New policy languages. Approval delegation. Remote audit export.
