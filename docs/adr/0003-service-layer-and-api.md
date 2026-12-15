# ADR-0003 - Service layer and loopback HTTP API

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M3

## Context

The assistant now has settings, observability and a data layer. M3 has to make those capabilities
usable by scripts and, later, by an agent loop, without letting transport concerns leak into the
rules. It also has to answer the questions a local service raises: who can call it, which folders
it may touch, what happens when a request is retried or stale, and how the shape can change without
breaking an existing script.

## Decisions

1. **A service layer owns the rules.** Tasks, notes, calendar, files and search are classes that
   take storage and a change bus. They validate input, enforce the workspace boundary, write through
   repositories and publish notifications. HTTP, the CLI and future jobs all call the same methods.
2. **Standard-library `http.server`, not a framework.** One thread per request, a small router and
   an explicit pipeline. This keeps the runtime dependency-free, lets the documentation work offline
   and avoids a framework's default behaviours (CORS, error pages, debug tracebacks) that would have
   to be turned off anyway.
3. **One bearer token, environment only.** `DA_API_TOKEN`, compared with `hmac.compare_digest`.
   Missing token means the server refuses to start; a wrong token is 401 with `WWW-Authenticate`.
4. **Loopback only, with host and origin guards.** Binding to a non-loopback host is a configuration
   error. Requests must carry a loopback `Host` (DNS-rebinding defence), and a cross-origin `Origin`
   is refused (no CORS is offered at all).
5. **Workspaces are an explicit allow-list.** A name-to-folder mapping, defaulting to a folder in the
   data directory. Paths are resolved and must remain inside the root, which also catches escaping
   symlinks; writes are atomic and size-limited.
6. **Optimistic concurrency over HTTP.** Reads carry `ETag: "<version>"`, writes send `If-Match` (or
   `version` in the body). A mismatch is 409 with both versions, so a stale tab cannot overwrite.
7. **Idempotency keys stored with the response.** `Idempotency-Key` on POST/PUT/PATCH replays the
   first response for 24 hours; the same key with a different request body is refused.
8. **Recurrence computed in the event's time zone.** `zoneinfo` expands daily/weekly/monthly rules in
   local time, so a 09:00 meeting stays at 09:00 across a clock change. Exceptions are stored rows
   keyed by the original start and are applied when the calendar is read.
9. **Limits with explicit behaviour.** A fixed-window rate limiter returns 429 with `Retry-After`;
   bodies over `max_request_bytes` return 413. Both limits are settings.
10. **Versioned paths and a written deprecation plan.** Everything is under `/api/v1`. A future v2
    ships alongside v1; v1 then gets `Deprecation`/`Sunset` headers and is removed only after its
    sunset date. The registry lives in code, the policy in `docs/API.md`.
11. **Hooks are loopback webhooks.** The service layer publishes `task.*`, `event.*` and `note.*`
    events; a background worker POSTs them to user-configured loopback URLs, retries once, and keeps
    the last 50 delivery results for `GET /api/v1/hooks`.
12. **Hand-written OpenAPI plus an offline explorer.** A static HTML page with a request builder and
    a JSON spec at `/api/openapi.json`; no CDN, no build step, no generated code to drift.

## Alternatives considered

### Transport

| Option | Why not |
| --- | --- |
| FastAPI + uvicorn | Adds a large dependency tree and a second process model for a single-user local tool; its docs UI loads assets from a CDN, which breaks offline use |
| Flask | Still a dependency; its development server is not meant to be the production answer, and the API surface here is small |
| Starlette alone | Lighter than FastAPI but still a dependency for routing that is ~60 lines here |
| `http.server` + custom router | Chosen: no dependencies, explicit pipeline, full control over the error envelope and docs |

### Authentication

| Option | Why not |
| --- | --- |
| No auth, loopback only | Any local process or browser page could drive the assistant; the brief explicitly asks for token protection |
| Cookie sessions | Invites CSRF and browser storage questions; a bearer header is simpler and cannot be sent by a cross-site form |
| Per-script tokens | Implies accounts and a permission model the brief excludes |
| Single bearer token, constant-time compare | Chosen: matches "one locally configured token" |

### Access boundary

| Option | Why not |
| --- | --- |
| Allow any path the process can read | One bad script could read or overwrite anything the user owns |
| Prefix string matching | `../` and symlinks defeat it; resolving the real path is the only honest check |
| Chroot or container | Heavy for a desktop tool; also breaks the "runs on your machine" simplicity |
| Resolved-path containment in named workspaces | Chosen: small, testable, and the boundary is visible in the API |

### Recurrence

| Option | Why not |
| --- | --- |
| Store every occurrence as a row | A daily series becomes thousands of rows; moving the series rewrites all of them |
| Expand in UTC and add seven days | Wrong across a clock change: the meeting drifts by an hour |
| A third-party recurrence library | `dateutil` is excellent, but this is a small rule set and the runtime is dependency-free |
| Expand in local time with `zoneinfo`, exceptions keyed by original start | Chosen: correct wall-clock behaviour with a small, reviewable implementation |

## Consequences

**Positive**

- One set of rules for every caller; the CLI and tests exercise the same code as HTTP.
- The security posture is explicit and testable: loopback, token, Host allow-list, no CORS,
  workspace containment, request limits.
- Retries and stale tabs are handled by protocol-level rules rather than ad-hoc client code.
- Recurrence behaviour is covered by clock-change tests, not by hope.

**Negative**

- The hand-written router and OpenAPI document must be kept in step with the routes; the route list
  and the spec are both small, but nothing generates one from the other.
- A thread-per-request server is adequate for one user and one token, not for high concurrency.
- The rate limiter is per process; two instances would each allow the full quota.
- Exceptions can move an occurrence into a window from outside it; the read path handles this, but
  a window that excludes the original occurrence still costs a wider scan.
- Hooks are fire-and-forget with one retry; a script that is down misses the event, though it is
  visible in the delivery log.

## Follow-ups

- M4: long-running work moves to background jobs that reuse these services and the same idempotency
  table for retries.
- M5: model calls record their cost on the existing request span.
- Later: an `Idempotency-Key` cleanup tied to retention (already covered by the retention policy),
  optional TLS for the rare user who wants to reach the API from another device, and generated
  OpenAPI from the route table if the surface grows.
