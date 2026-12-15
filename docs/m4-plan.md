# M4 - Concurrent work, streaming and background jobs: plan

**Scope.** M4 keeps the API responsive while slow work happens: a durable job queue with
priorities and retries, a bounded worker pool, scheduled reminders and a daily briefing, resumable
validated uploads, one live progress feed, streaming answers the client can stop, a small cache,
and job-level traces. No model calls yet.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A retried job duplicates its side effects | Medium | High | The notes import runs in one transaction, so a failed attempt leaves nothing behind; uploads and schedules enqueue with idempotency keys |
| A crash loses queued or running work | Medium | High | Jobs live in SQLite; a running job holds a lease, and the next start reclaims expired leases and counts the attempt |
| Background work starves the API | Medium | High | Workers are a separate, bounded pool; requests never wait for a worker, and the queue can be paused |
| A permanently failing job retries forever | Medium | Medium | Exponential backoff with jitter, a maximum attempt count, and a dead state that waits for a human |
| A burst of uploads fills the disk | Low | High | A hard upload size limit, a private temporary file, and cancellation that deletes it |
| A file that lies about its type is imported | Medium | High | Size, optional SHA-256 and a first-bytes check against the extension and declared content type before the file enters a workspace |
| A streaming client keeps a thread forever | Medium | Medium | Keep-alive comments, a bounded subscription backlog, and disconnect cancellation for streams that opt in |
| The cache shows out-of-date information | Medium | Medium | Short TTL, explicit invalidation on task/note/event changes, and a namespace so only derived data is cached |
| A schedule storms after a long sleep | Medium | Medium | Per-schedule catch-up policy: run late once, drop, or merge into one run |
| Clock changes move a reminder | Medium | Medium | Schedules reuse the calendar's local-time recurrence rules |

## Assumptions

1. Concurrency is thread-based. SQLite writes are serialised by `BEGIN IMMEDIATE`; the API is I/O bound, so threads keep the code simple and the stdlib-only rule intact.
2. Two workers by default, configurable. Requests are served by the HTTP server's threads, never by job workers.
3. A job is `queued`, `running`, `succeeded`, `failed` (retry pending), `dead` or `cancelled`. `failed` is transient and becomes `queued` again.
4. Retries use `min(base * 2^(attempt-1), cap)` plus up to 10% jitter. After `job_max_attempts` the job is dead and can be retried by hand.
5. A worker holds a lease (`job_lease_s`) and refreshes it every third of that time. An expired lease is a failed attempt.
6. Cancellation is cooperative: the queue records the request and handlers check between steps. A cancelled import rolls back.
7. Missed schedules follow the stored policy: `run_late` runs once, `drop` skips, `merge` runs once with `missed: true`.
8. Uploads are chunked by explicit offset, so a dropped connection resumes where it stopped. Completion verifies size, optional checksum and content type.
9. Streaming uses Server-Sent Events over the existing HTTP server: one-way, resumable with `Last-Event-ID`, and cancelled by closing the connection.
10. One hub carries every event; subscribers can watch one job or everything. The last 500 events are kept in memory for reconnects.
11. Cached values are JSON with a TTL (300 s by default). Anything derived from tasks, notes or events is invalidated when they change.
12. Every job state change and every attempt is recorded through the M1 recorder and in `job_runs`.

## What the brief does not tell us

- **What happens to a job that was running when the process died?** Its lease expires and the next start treats it as a failed attempt, so it retries rather than vanishing.
- **How many retries is "keeps failing"?** Five by default, then dead. Dead jobs are visible, never silently dropped, and can be requeued.
- **Which jobs may run late?** A reminder should; a demo stream should not. The policy is stored per schedule rather than guessed per kind.
- **What does "checked for safety" mean for an upload?** Size, checksum and content sniffing; the file is only moved into the workspace after all three pass.
- **How is a stream stopped?** Closing the connection stops the generator; streams started with `cancel_on_disconnect` also cancel the job.
- **Is the cache allowed to serve stale data?** No. A write to tasks, notes or events drops the derived entries immediately; the TTL is only a backstop.
- **Can the queue be paused?** Yes, globally or per kind, in memory for the life of the process; a restart resumes everything.

## Definition of done

- [x] `uv run pytest` covers the queue, retries, dead letters, lease recovery, cancellation, pausing, schedules and clock changes, uploads, the feed, the cache and every new endpoint, with no network.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant jobs stats` shows counts and the oldest ready job.
- [x] `uv run desktop-assistant api serve` starts workers and the scheduler alongside the API.
- [x] `POST /api/v1/streams` followed by `GET /api/v1/jobs/{id}/events` sends chunks as they are produced, and closing the connection cancels the job.
- [x] A queued job survives a process restart and is claimed afterwards.
- [x] A failing job retries with growing waits, then becomes dead; `POST /jobs/{id}/retry` requeues it.
- [x] An upload resumes at the stored offset after a restart, rejects a bad checksum and a lying content type, and can be cancelled.
- [x] A weekly 07:00 reminder keeps 07:00 local across a clock change; missed work follows its policy.
- [x] `GET /api/v1/events` carries updates for several jobs at once.
- [x] `GET /api/v1/briefing` is cached and is recomputed after a task changes.
- [x] `GET /api/v1/jobs/{id}` shows attempts, and the run trace contains `job.*` events.
- [x] `git status --short` shows no database, no upload and no token.

## Out of scope for M4

- Moving CPU-heavy steps to another process (the optional stretch).
- Durable pause state across restarts.
- WebSocket transport and server push other than SSE.
- Model calls and agent workflows (M5, M7).
