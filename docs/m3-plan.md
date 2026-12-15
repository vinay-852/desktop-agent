# M3 - Service layer and local API: plan

**Scope.** M3 exposes the assistant through one service layer and one loopback HTTP API:
tasks, notes, calendar with recurrence, files inside user-named workspaces, search, history,
idempotent writes, request limits, change hooks and per-request traces. It is not the agent
loop and it makes no model calls.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A script reaches a file outside the folder the user allowed | Medium | High | Every path is resolved and checked against the workspace root; absolute paths, `..` and escaping symlinks are refused with 403 |
| Anyone on the same network reaches the API | Medium | High | The server binds loopback only (non-loopback hosts are rejected at config validation), requires a bearer token, validates the Host header and refuses cross-origin requests |
| A restarted import script duplicates thousands of records | High | Medium | `Idempotency-Key` replays the first response; the same key with a different body is a 409 |
| A stale browser tab overwrites newer data | Medium | High | `ETag` on reads and `If-Match` on writes; a mismatch is a 409 with both versions |
| A recurring meeting lands at the wrong hour after a clock change | Medium | Medium | Recurrence expands in the event's own time zone, so wall-clock time is preserved and the UTC instant moves |
| One bad request crashes the server or leaks internals | Medium | High | Every failure becomes the same JSON envelope; unexpected errors are logged with a request id and answered generically |
| A flood of requests or a huge body exhausts the process | Low | Medium | Fixed-window rate limit per token (429 + Retry-After) and a request-body cap (413) |
| A hook endpoint hangs and slows every write | Medium | Medium | Deliveries happen on a background thread with a short timeout and one retry |
| An API change breaks an existing script | Medium | Medium | Everything lives under `/api/v1`; the version registry documents the deprecation plan |
| A file write is half-complete when the laptop dies | Low | High | Writes go to a temporary file and are renamed into place |

## Assumptions

1. The API is a single-user, single-token, loopback service. There are no accounts or roles.
2. Transport is the standard-library `http.server` with one thread per request. No web framework, so the runtime stays dependency-free and the docs work offline.
3. The token is environment-only (`DA_API_TOKEN`) and compared in constant time. `api token` generates one; the server refuses to start without it.
4. `api_host` may only be a loopback name; a non-loopback value is a configuration error, not a warning.
5. Workspaces are a name-to-folder mapping. The default is a `workspace` folder inside the data directory. Every file operation is confined to a root by resolved path.
6. Recurrence supports daily, weekly (optionally by weekday) and monthly rules with `count`, `until`, `interval` and a time zone. Exceptions are keyed by the occurrence's original start.
7. Two writers use optimistic concurrency: `If-Match` (or `version` in the body) must match, otherwise 409.
8. Idempotency keys are stored with the response for 24 hours; retention prunes expired rows.
9. Limits: 600 requests/minute and 1 MiB bodies by default, both configurable.
10. Hooks are loopback HTTP POSTs only. A local script that wants richer behaviour can poll `/api/v1/hooks`.
11. Every request is recorded through the M1 recorder with its run id, method, path, status and duration.
12. Errors use one envelope: `{"error": {"code", "message", "request_id", "details"}}`.

## What the brief does not tell us

- **Is the token per script?** No. The brief allows one local token; per-script tokens would imply accounts. Scripts are told apart by their requests, not their credentials.
- **What does "documentation you can try out" mean offline?** A self-contained HTML explorer plus an OpenAPI 3.1 document, both served locally with no CDN.
- **What happens when a workspace folder is missing?** Reads return 404; a write creates the folder inside the allowed root. Nothing outside a root is ever created.
- **What does "safe repeating" cover?** POST, PUT and PATCH with an `Idempotency-Key`. GET is naturally safe.
- **Should a moved occurrence be keyed by its new time?** No: exceptions are keyed by the original start, so moving an occurrence twice still replaces the same exception.
- **What does rate limiting protect?** The single local process and its database; the limit is global because there is one token.
- **How are API versions retired?** A new version ships alongside the old one; the old one gains `Deprecation`/`Sunset` headers and a date, then is removed after that date. Nothing is removed silently.

## Definition of done

- [x] `uv run pytest` covers services, recurrence and clock changes, workspace escapes, auth, host/origin guards, errors, ETags, idempotency, limits, hooks, versions and request traces, all in process with no network.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant api token` prints a token and how to export it.
- [x] `uv run desktop-assistant api routes` lists the surface.
- [x] `uv run desktop-assistant api serve` refuses to start without `DA_API_TOKEN`, then serves on loopback with an explorer at `/`.
- [x] A request with no token gets 401, a wrong Host gets 403, a stale `If-Match` gets 409, a repeated `Idempotency-Key` replays, and a 4th request beyond a limit of 3 gets 429 with `Retry-After`.
- [x] `GET /api/v1/calendar` expands a weekly series across a clock change and reports clashes.
- [x] A path with `..` or an escaping symlink gets 403 and touches nothing outside the workspace.
- [x] `GET /api/v1/hooks` shows the endpoints and what each was told.
- [x] `git status --short` shows no database, no token and no data directory.

## Out of scope for M3

- Background jobs and streaming (M4).
- LLM calls and the agent loop (M5).
- Multi-user accounts, remote access and TLS.
- WebSocket or server-sent event streams.
