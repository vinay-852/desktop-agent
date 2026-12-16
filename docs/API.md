# Local API guide

The assistant serves one HTTP API on loopback. This page is the contract: authentication,
limits, error shape, versioning and the endpoint list. The interactive explorer is at `/`
when the server runs, and the machine-readable description is at `/api/openapi.json`.

## Starting the server

```bash
export DA_API_TOKEN="$(desktop-assistant api token)"
desktop-assistant api serve
# listening on http://127.0.0.1:8765 (loopback only)
```

`api serve` refuses to start without `DA_API_TOKEN`, and refuses a non-loopback `api_host`.
The token is read from the environment only and never written to a config file or a log.

## Authentication

Every endpoint except `/` and `/api/openapi.json` requires:

```
Authorization: Bearer <token>
```

Missing or wrong tokens get `401` with `WWW-Authenticate: Bearer`. There is exactly one token:
this is a single-user local tool, not a multi-user service.

## Safety model

| Guard | Behaviour |
| --- | --- |
| Binding | Loopback only (`127.0.0.1`, `::1`, `localhost`); anything else is a configuration error |
| Host header | Must name a loopback host, otherwise `403 host_not_allowed` (DNS-rebinding defence) |
| Origin header | A cross-origin `Origin` is refused with `403 origin_not_allowed`; no CORS headers are ever sent |
| Token | Constant-time comparison, `401` on mismatch |
| Request body | Larger than `max_request_bytes` is `413 payload_too_large`; chunked transfer encoding, a malformed or negative `Content-Length` and conflicting duplicate lengths are `400` |
| Framing | Requests must use `Content-Length`; the server does not decode chunked bodies |
| Rate | More than `rate_limit_per_minute` is `429 rate_limited` with `Retry-After` |
| Files | Every path is resolved inside a named workspace; escapes are `403 path_not_allowed` |

## Errors

Every failure uses one envelope:

```json
{
  "error": {
    "code": "version_conflict",
    "message": "task 'tsk_…' is at version 2, not 1: reload the record and reapply the change",
    "request_id": "9f2c1a4b7d10",
    "details": {"expected_version": 1, "current_version": 2}
  }
}
```

| Status | Code | When |
| --- | --- | --- |
| 400 | `invalid_request`, `unknown_field`, `invalid_json`, `invalid_query` | A value or field the endpoint cannot accept |
| 401 | `unauthorized` | Missing or wrong token |
| 403 | `path_not_allowed`, `host_not_allowed`, `origin_not_allowed` | The request left the allowed boundary |
| 404 | `not_found` | No such record, workspace, path or endpoint |
| 405 | `method_not_allowed` | The path exists, the method does not; `Allow` lists the valid ones |
| 409 | `version_conflict`, `merge_conflict`, `idempotency_key_reused` | A stale or conflicting write |
| 413 | `payload_too_large` | Body over the limit |
| 415 | `unsupported_media_type` | JSON endpoint called with another content type |
| 429 | `rate_limited` | Rate limit exceeded |
| 500 | `internal_error` | Unexpected failure; details stay in the local log |
| 503 | `not_configured` | The server has no token configured |

`request_id` also appears in the `X-Request-Id` response header and in the local run trace, so a
failed call can be traced to the exact log lines and observability entry.

## Concurrency and retries

- `GET` on a single record returns `ETag: "<version>"`. Send `If-None-Match` to get `304` when
  nothing changed.
- `PATCH`/`PUT`/`DELETE` accept `If-Match: "<version>"` (or `version` in the body). A stale version
  is `409 version_conflict`; the current record is untouched.
- `POST`/`PUT`/`PATCH` accept `Idempotency-Key: <string>`. The first response is stored for 24 hours
  and replayed on retry with `Idempotent-Replay: true`. The same key with a different body is
  `409 idempotency_key_reused`.
- Note bodies can be merged: send `base_version` with a new `body` and edits to different lines are
  combined. Overlapping edits are `409 merge_conflict` with the marked text in `details`.

## Versions

Everything is under `/api/v1`. `X-API-Version` is set on every API response.

The retirement plan is deliberate and slow:

1. A new shape ships as `/api/v2` alongside `/api/v1`; both are supported.
2. `/api/v1` then answers with `Deprecation: true` and a `Sunset` date, documented here.
3. After that date the v1 routes are removed and `/api/v1/...` returns `404 not_found`.

No version is removed in the same release that introduces its replacement.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/health` | Status, app version, API version, schema version |
| GET | `/api/v1/tasks` | List tasks (`status`, `limit`, `offset`) |
| POST | `/api/v1/tasks` | Create a task |
| GET | `/api/v1/tasks/{id}` | Read a task (`ETag`) |
| PATCH | `/api/v1/tasks/{id}` | Change a task (`If-Match`) |
| POST | `/api/v1/tasks/{id}/complete` | Mark done |
| POST | `/api/v1/tasks/{id}/reopen` | Reopen |
| DELETE | `/api/v1/tasks/{id}` | Soft-delete |
| POST | `/api/v1/tasks/{id}/restore` | Bring back |
| GET | `/api/v1/tasks/{id}/history` | Change history |
| GET/POST | `/api/v1/notes` | List / create notes |
| GET/PATCH/DELETE | `/api/v1/notes/{id}` | Read / change (or merge) / soft-delete |
| POST | `/api/v1/notes/{id}/restore` | Bring back |
| GET | `/api/v1/notes/{id}/history` | Change history |
| GET | `/api/v1/calendar` | Expand a window (`start`, `end`, `tz`) with clashes |
| POST | `/api/v1/calendar` | Create an event or a recurring series |
| GET/PATCH/DELETE | `/api/v1/calendar/{id}` | Read / change / soft-delete |
| POST | `/api/v1/calendar/{id}/exceptions` | Cancel or move one occurrence |
| GET | `/api/v1/search` | Search notes, tasks and messages (`q`, `kind`, `limit`) |
| GET | `/api/v1/workspaces` | The folders the assistant may touch |
| GET | `/api/v1/files` | List a directory (`workspace`, `path`) |
| GET/PUT/DELETE | `/api/v1/files/content` | Read / write / delete a file |
| GET | `/api/v1/hooks` | Configured hook URLs and recent deliveries |
| GET | `/api/openapi.json` | OpenAPI 3.1 description |
| GET | `/` | Offline API explorer |

## Recurring events

```json
{
  "title": "Stand-up",
  "starts_at": "2026-03-22T09:00:00Z",
  "ends_at": "2026-03-22T09:15:00Z",
  "recurrence": {"freq": "weekly", "timezone": "Europe/London", "byweekday": ["MO", "WE"]}
}
```

`freq` is `daily`, `weekly` or `monthly`; `interval`, `count` and `until` are optional;
`byweekday` applies to weekly rules. Expansion happens in the rule's time zone, so the local time
stays fixed across clock changes and the UTC instant moves. Monthly rules follow RFC 5545: a rule
on the 31st skips months that do not have a 31st, and an occurrence that falls in a clock-change gap
is skipped rather than moved.

Cancel or move one occurrence:

```json
{"original_start": "2026-03-29T08:00:00Z", "cancelled": true}
{"original_start": "2026-03-29T08:00:00Z", "starts_at": "2026-03-30T14:00:00Z"}
```

## Hooks

Set loopback URLs to be told when tasks or events change:

```bash
export DA_HOOK_URLS="http://127.0.0.1:9000/assistant-events"
```

Each delivery is `POST` with `X-Assistant-Event` and a body of
`{"event": "task.completed", "occurred_at": "...", "data": {...}}`. Delivery happens in the
background with one retry. `GET /api/v1/hooks` shows the URLs and the last 50 results, so the user
can see what each local script was told.

## Example session

```bash
TOKEN="$(desktop-assistant api token)"
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/api/v1/health
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"title": "Book a van"}' http://127.0.0.1:8765/api/v1/tasks
curl -s -H "Authorization: Bearer $TOKEN" \
     'http://127.0.0.1:8765/api/v1/calendar?start=2026-03-20T00:00:00Z&end=2026-04-01T00:00:00Z&tz=Europe/London'
```
