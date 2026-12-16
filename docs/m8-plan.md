# M8 - Safety, control and trust: plan

**Scope.** Make it safe to hand real data and real actions to the assistant: untrusted content
cannot steer it, a settings-driven policy decides every action, writes wait for approval, dry-run
previews them, an auditable hash chain records what happened, personal data is tokenised before
model calls, spend and file access raise alerts, and the user can export or permanently erase
everything.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A document or email contains instructions that hijack the assistant | High | High | Instruction-like text is detected, wrapped as untrusted, reported in warnings, and cannot drive a write without approval |
| An assistant does something the user did not allow | Medium | High | A settings-driven policy checks tools, workspaces and budget before every call |
| A write happens while the user is away | High | Medium | Mutating actions are queued as approvals and only run when the user approves |
| The user cannot tell what would happen | Medium | Medium | Dry-run returns the exact action and arguments without executing |
| Someone edits the record of what happened | Medium | High | Every audit entry hashes the previous one; verification names the first broken entry |
| Personal data reaches the model provider | High | High | Emails, phones, IBANs, cards and postcodes are replaced with stable conversation-scoped tokens and restored locally |
| A runaway job or a costly model drains the budget | Medium | High | Per-assistant daily spend limits and a spend alert; file-access alerts on indexing runs |
| Deletion leaves copies behind | Medium | High | Purge removes every user table, traces, logs, uploads and artifacts, then VACUUMs and verifies |
| The local API is attacked | Medium | High | Threat review with findings and mitigations, documented in `docs/API-THREAT-REVIEW.md` |

## Assumptions

1. Safety is on by default; turning it off is a debugging setting.
2. The policy reads `require_approval`, `assistant_limits` (tools, workspaces, daily spend), `spend_alert_usd`, `file_access_alert_threshold` and `pii_redaction_enabled` from settings, so rules are data.
3. A tool call proposed after reading untrusted content is always approval-worthy, whatever the action.
4. Approvals are rows, so they survive restarts; approving executes through the same tool registry, rejecting changes nothing.
5. Dry-run previews every tool call and never executes, even read-only ones.
6. The audit chain is append-only in application code; verification recomputes hashes and sequence numbers.
7. PII tokens are per conversation and stable, and the mapping never leaves the machine; model replies are restored before display.
8. Alerts are one per kind per day and are acknowledged, not deleted.
9. Export is a JSON bundle of every user table plus optional workspace files; deletion needs the phrase `DELETE EVERYTHING`.
10. Deletion is total by request, including the audit log, and leaves only a final receipt entry with counts.
11. Workspace source files are kept unless the user explicitly asks to delete them too.
12. The API threat review is written findings, not a claim of invulnerability.

## What the brief does not tell us

- **What counts as "harmful instructions"?** A small set of instruction-shaped patterns; it is a filter, not a proof, and it reports rather than silently trusting.
- **Which actions need approval by default?** None: the checks are always wired, and the example
  config recommends the mutating set for users who want it.
- **Does dry-run include reads?** It previews every call, so nothing at all happens.
- **What happens to an approval after a restart?** It is still pending; the queue is a table.
- **Can the audit be trusted absolutely?** No; it detects edits to the table itself, but an attacker with full file access could rewrite the whole chain. It is tamper-evident, not tamper-proof.
- **What does deletion cover?** All tables, traces, logs, uploads, generated artifacts, and optionally workspace files; there are no backups by design.
- **Are alerts actionable?** They are listed and acknowledged; acting on them is the user's choice.

## Definition of done

- [x] `uv run pytest` covers policy limits, approvals, dry-run, injection detection and warnings, audit verification and tampering, PII tokenisation and restoration, alerts, export, permanent deletion and every endpoint.
- [x] `uv run ruff check .` is clean.
- [x] `desktop-assistant approvals`, `approve`, `reject`, `audit --verify`, `alerts`, `data summary/export/delete` work.
- [x] A hostile document produces a warning in the answer and cannot silently create data.
- [x] A mutating assistant action creates a pending approval; approving executes it, rejecting does not.
- [x] Dry-run shows the action without creating anything.
- [x] `audit --verify` reports valid, and reports the broken entry after a row is edited.
- [x] A model call contains `[EMAIL_1]`, not the address, and the reply shows the address again.
- [x] Deletion verifies that tables are empty and the trace/log directories are gone.
- [x] `docs/API-THREAT-REVIEW.md` lists the exposures and mitigations.

## Out of scope for M8

- Encryption at rest and OS-level sandboxing.
- A malware scanner for uploads.
- Tamper-proof audit storage outside the local database.
- Multi-user authorisation.
