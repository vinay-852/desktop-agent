# ADR-0008 - Safety policy, approvals, audit and data control

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M8

## Context

The assistant now reads documents, drafts messages, writes tasks and events, and spends money. A
user handing it real data needs four guarantees: content cannot hijack it, it only does what the
user allowed, the user can see and approve what it would do, and the user can take the data out or
erase it completely. The record of what happened must be checkable.

## Decisions

1. **Untrusted content is labelled, scanned and wrapped.** Instruction-shaped patterns in documents,
   emails and tool output are detected, reported as warnings, and the text is wrapped in an
   `<untrusted>` block with a standing instruction to treat it as data. A tool call proposed after
   untrusted content is read is always approval-worthy.
2. **Rules are settings, not code.** `require_approval`, `assistant_limits` (tools, workspaces,
   daily spend), alert thresholds and PII redaction are configuration. The policy evaluates them
   before every tool call and returns allow, deny, or approval with a preview.
3. **Approvals are rows and execute through the same tools.** A pending approval survives a restart;
   approving calls the tool registry, rejecting changes nothing. Both are audited.
4. **Dry-run previews every call.** It returns the action, arguments, workspace and whether it
   mutates, and never executes, so the user can judge before approving.
5. **The audit log is a hash chain.** Each entry hashes the previous hash plus its canonical payload;
   verification recomputes the chain and names the first broken sequence. The application never
   updates the table. It is tamper-evident, not tamper-proof.
6. **PII is tokenised before model calls.** Emails, phones, IBANs, cards and postcodes become
   `[EMAIL_1]`-style tokens scoped to the conversation and stable across turns; the mapping stays in
   the local database and replies are restored before display.
7. **Alerts are one per kind per day.** Spend is measured from the call ledger; file access from the
   indexing run. Alerts are listed and acknowledged, not deleted.
8. **Deletion is total and verified.** Every user table, trace, log, upload and generated artifact
   is removed, the database is VACUUMed, and the result reports row counts and leftover files.
   Workspace source files are only deleted on an explicit second request.
9. **Export is plain JSON.** Every user table plus optional workspace files in base64, so the user
   can leave with their data without a tool.

## Alternatives considered

| Option | Why not |
| --- | --- |
| Prompt-only guardrails | A model can be persuaded; a deterministic policy before the tool call is the backstop |
| A separate policy server | A second process for a local tool; settings plus a small evaluator is enough |
| Approval by chat reply | Ambiguous and easy to forge; an explicit approval id with an approve/reject endpoint is auditable |
| Logging to a plain file | No integrity check; a hash chain in SQLite detects edits with no extra service |
| PII redaction at the API edge only | The model call is the exit point, so redaction belongs in the gateway where every call passes |
| Soft-delete for "delete everything" | The brief asks for truly gone; soft rows and traces would remain |

## Consequences

**Positive**

- Hostile text is visible in warnings instead of silently steering the assistant.
- The user can see exactly what an action would do, approve it, and read a verifiable history.
- Personal data does not leave the machine in model prompts.
- Spend and unusual file access are visible before they become a surprise.
- "Leave with my data" and "erase everything" are one command each, with verification.

**Negative**

- Pattern-based injection detection misses paraphrases and over-flags some text.
- Approval fatigue is real if too many actions are gated; defaults gate mutations only.
- The audit chain cannot protect against an attacker who rewrites the whole file and the code.
- PII regexes can miss unusual formats or redact something that is not personal data.
- Purging deletes the audit history as well, which is the price of "truly gone".

## Follow-ups

- M9: workflows and multi-agent runs consult the same policy and audit.
- M10: dashboards over the audit and alert tables, and a retention policy for audit entries.
- Later: OS-level sandboxing, encrypted storage and a signed audit export.
