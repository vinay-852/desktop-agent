# Local API threat review

Scope: the loopback HTTP API, its authentication, the file and document surfaces, the model gateway
and the data directory. This is a written review with findings and mitigations, not a claim that
the API is invulnerable.

## Assets

- The user's records: tasks, events, notes, conversations, memories, documents and index.
- The single local API token and the provider API keys.
- The ability to spend money through the model gateway.
- The files inside configured workspaces, and the data directory.

## Trust boundaries

1. **The network**: loopback only. The server refuses a non-loopback `api_host`, validates the
   `Host` header and rejects a cross-origin `Origin`.
2. **The token**: one bearer token, compared with `hmac.compare_digest`, read from
   `DA_API_TOKEN` only.
3. **The filesystem**: paths resolve inside named workspaces; symlink escapes and `..` are refused.
4. **The model provider**: the only outbound connection; prompts are PII-tokenised first.
5. **Content the assistant reads**: documents, emails and tool output are untrusted data, scanned
   and wrapped, and cannot drive a write without approval.

## Findings

| # | Exposure | Risk | Mitigation | Residual |
| --- | --- | --- | --- | --- |
| 1 | Any local process can call the API | High | Bearer token required for every data route; constant-time compare | A process that can read the token from the environment can impersonate the user |
| 2 | A malicious web page could call loopback | High | No CORS headers, `Origin` refused, `Host` allow-list (DNS-rebinding defence) | A browser extension with host permissions could still try; the token stops it |
| 3 | Token in logs or responses | High | Never stored; redaction registry scrubs it; tests grep responses and traces | A debugger or memory dump could see it |
| 4 | Path traversal / symlink escape | High | Resolved-path containment in workspaces, absolute and `..` refused | A TOCTOU race between check and open is possible on a shared filesystem |
| 5 | Prompt injection from documents | High | Instruction patterns flagged, content wrapped as untrusted, writes need approval | Paraphrased instructions may pass the pattern filter |
| 6 | PII sent to a provider | High | Tokenised before the call, restored locally, mapping never leaves | Regexes miss unusual formats |
| 7 | Runaway spend | Medium | Per-assistant daily limits, spend alerts, call ledger | A model with no configured limit can still spend |
| 8 | Unusual file access | Medium | File-access alert per indexing run, workspace boundary | Reads inside an allowed workspace are legitimate |
| 9 | Upload abuse (size, type, zip bombs) | Medium | Size cap, chunked offset, SHA-256, content sniffing, no archive expansion | A crafted file that passes sniffing is still stored |
| 10 | Request flooding | Medium | Fixed-window rate limit, body cap, worker pool separate from request threads | The limit is per process and resets on restart |
| 11 | Idempotency key abuse | Low | Key + request hash stored, mismatch refused | Keys are not tied to a client identity (single user) |
| 12 | SQL injection | Low | Parameterised queries everywhere; identifiers come from internal constants | None found |
| 13 | XSS in the explorer | Low | No user data is rendered; token in session storage; no external scripts | A future UI must escape user content |
| 14 | Audit tampering | Medium | Hash chain verified on demand | An attacker with full file access can rewrite the chain |
| 15 | Deletion leaving copies | Medium | Purge covers tables, traces, logs, uploads and artifacts, then VACUUM | Filesystem snapshots or backups outside the tool are out of reach |
| 16 | Hook SSRF | Low | Hook URLs must be `http` on loopback | A local service could receive assistant events |
| 17 | Malicious model output | Medium | Tool allow-list, policy, approvals; model output is not executed | A model can still write a misleading answer |
| 18 | Denial through large documents | Low | File-size cap and chunk limit | A huge workspace takes time to index |

## Verified controls

- Loopback-only binding and host allow-list: `test_api_core.py`.
- No cross-origin requests: `test_api_core.py`.
- Token required, wrong token rejected, no token in responses or traces: `test_api_core.py`,
  `test_api_models.py`.
- Workspace containment and symlink escape: `test_services_files.py`, `test_api_resources.py`.
- Injection detection and warnings: `test_safety.py`.
- Approvals and dry-run: `test_safety.py`, `test_api_safety.py`.
- Audit verification and tamper detection: `test_safety.py`, `test_api_safety.py`.
- PII tokenisation and restoration: `test_safety.py`.
- Spend and file-access alerts: `test_safety.py`.
- Permanent deletion and verification: `test_safety.py`, `test_api_safety.py`.

## Not covered

- OS-level sandboxing of the process.
- Encryption at rest.
- Multi-user or remote access (out of scope for a single-user local tool).
- Malware scanning of uploaded files.
- Protecting against a user who is themselves the attacker.
