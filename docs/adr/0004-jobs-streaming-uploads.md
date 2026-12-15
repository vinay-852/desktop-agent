# ADR-0004 - Background jobs, streaming and resumable uploads

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M4

## Context

Some work takes longer than a request should: generating a long answer, importing a file,
composing a briefing. The assistant has to stay responsive, survive restarts, retry transient
failures without duplicating side effects, and tell the user what is happening. M3 already
provides the service layer, the loopback API, idempotent writes and the workspace boundary, so
M4 has to add concurrency without breaking any of those guarantees.

## Decisions

1. **The queue lives in SQLite, the project's own storage.** Jobs are rows; claiming is an
   `UPDATE ... WHERE status = 'queued'` inside `BEGIN IMMEDIATE`, so two workers cannot take the
   same job. No Redis, no broker, no second process to supervise - which the ground rules exclude
   anyway.
2. **A bounded worker pool, separate from request threads.** `workers` threads claim jobs; the HTTP
   server keeps its own threads. A queue full of slow work can delay other jobs, never a request.
   Threads rather than asyncio because every operation is blocking SQLite I/O and the stdlib-only
   rule rules out an async stack.
3. **Leases and recovery.** A claimed job carries `lease_expires_at`. A keeper thread refreshes it
   while the job runs. On startup, expired leases are treated as failed attempts, so work survives a
   crash without being silently lost.
4. **Exponential backoff with jitter, then a dead letter.** Retry delay is
   `min(base * 2^(attempt-1), cap)` plus up to 10% jitter. After `job_max_attempts` the job becomes
   `dead`: visible, inspectable, requeueable by hand. Nothing loops forever.
5. **Cooperative cancellation.** `POST /jobs/{id}/cancel` sets a flag; handlers call
   `check_cancelled()` between steps and raise. The import runs in a single transaction, so a
   cancelled or failed import leaves no partial data.
6. **Per-schedule catch-up policies.** A reminder that was missed should still be delivered; a
   streamed demo should not replay. Each schedule stores `run_late`, `drop` or `merge`, and the
   scheduler applies it after a sleep, a reboot or a clock change.
7. **Server-Sent Events for streaming.** SSE is one-way, plain HTTP, works through the existing
   stdlib server, resumes with `Last-Event-ID` from a bounded in-memory buffer, and stops when the
   client closes the connection. A WebSocket would need a second protocol implementation and adds
   nothing the brief asks for.
8. **Resumable uploads by explicit offset.** `POST /uploads` opens a private temporary file,
   `PUT ?offset=N` writes a chunk, `complete` verifies size, optional SHA-256 and content type
   before atomically moving the file into a workspace. Interrupted uploads resume at the stored
   offset; cancellation deletes the temporary file.
9. **One event hub for everything.** Jobs, uploads and schedules publish to one hub with monotonic
   ids; clients subscribe to one job or to all. This is the "single live progress feed" without a
   second service.
10. **A small cache with explicit invalidation.** Derived results (the briefing) are cached with a
    TTL, and any task, note or event change drops them immediately. The TTL is a backstop, not the
    correctness mechanism.
11. **Job observability in two places.** Every state change goes through the M1 recorder (`job.*`
    events with job id, kind, attempts and duration), and every attempt is a row in `job_runs`, so
    the API can show what happened after the process is gone.

## Alternatives considered

### Queue

| Option | Why not |
| --- | --- |
| Celery, RQ, Dramatiq | Require Redis or RabbitMQ, which the ground rules forbid; also a second process to run |
| In-memory `queue.Queue` | Fast, but every queued and running job disappears on restart, which the brief explicitly forbids |
| A file per job | Reimplements atomic claim, ordering and recovery by hand with worse failure modes |
| SQLite table with a lease | Chosen: atomic, durable, inspectable with the tools already in the project |

### Concurrency

| Option | Why not |
| --- | --- |
| `asyncio` with `to_thread` | Adds an async stack and the blocking-event-loop trap for no gain; the work is I/O bound |
| One thread per job | Unbounded; a burst of jobs exhausts the process |
| `multiprocessing` for every job | Process start-up and IPC for work that is mostly file and database I/O |
| Bounded thread pool + separate HTTP threads | Chosen: predictable, small, and easy to reason about with SQLite |

### Streaming

| Option | Why not |
| --- | --- |
| WebSocket | Bidirectional, but the brief needs server-to-client progress and a stop; SSE covers both with less machinery |
| Long polling | Latency and repeated requests; the feed is the point |
| Chunked plain text | No event names, no ids, no replay |
| Server-Sent Events | Chosen: HTTP, resumable, cancellable by disconnecting |

### Uploads

| Option | Why not |
| --- | --- |
| Single request body | A dropped connection restarts from zero; the brief asks for resumable |
| S3-style multipart | No object store in a local tool |
| Offset-based chunks + checksum + sniff | Chosen: resumable, verifiable and bounded |

## Consequences

**Positive**

- A crash no longer loses work; the queue is inspectable with `sqlite3` and the CLI.
- Requests stay fast under load because workers are a separate bounded pool.
- Retries cannot duplicate an import, because the import is one transaction.
- The user can see every job, its attempts and its error, and stop long work.
- Streaming and uploads reuse the M3 boundary and auth rather than opening a new surface.

**Negative**

- One process owns the queue; two API processes on the same database would need a shared worker
  story (the lease makes it safe, but not fair).
- A single write transaction for a large import blocks other writers for its duration.
- The event buffer is in memory: a reconnect after a restart only sees events published since.
- Pause state is in memory and resets on restart.
- Content sniffing is a heuristic; it catches obvious mismatches, not every crafted file.

## Follow-ups

- M5: model calls become jobs that record `cost_usd` on their span and stream tokens through the
  same SSE endpoint.
- M6: document import feeds the index; the import job kind is the seam.
- Later: a durable pause flag, a process pool for CPU-heavy kinds, and retention for terminal jobs
  and old `job_runs`.
