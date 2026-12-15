# ADR-0002 - SQLite storage, history and concurrency

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** project author
- **Milestone:** M2

## Context

M2 has to remember tasks, events, notes, conversations, workflows and long-term memory, on one
machine, with no database server and no network. The data shape will change between releases, so
schema changes must be ordered and reversible. The user expects yesterday's data after an upgrade,
a way back to an older version of a note, and an honest answer to "what happens when I delete
this?". Two writers can reach the same record: a background job and an interactive request.

M1 established a stdlib-only runtime, `0700` data directories, ISO-8601 UTC timestamps and a
redaction layer. M2 has to fit that foundation rather than replace it.

## Decisions

1. **Standard-library `sqlite3`, behind repositories.** No ORM, no migration framework. The schema
   is small and fixed; the repository layer is where the value is. This keeps the runtime
   dependency-free and the SQL visible for review.
2. **Migrations are ordered statement lists with a ledger.** Each migration runs inside one
   transaction and records version, name, checksum and timestamp. The checksum is verified on every
   open, so editing an applied migration is refused. Reversal is implemented where it is honest and
   refused where it is not.
3. **Soft deletion by default, with a trash window.** `deleted_at` hides a row from every query and
   keeps it recoverable. Retention erases trash after 30 days, history after 365 days, run traces
   after 30 days. Live user content is never erased by age.
4. **Optimistic concurrency on a `version` column.** A write states the version it read; a mismatch
   raises `ConflictError` with the current version. WAL plus `BEGIN IMMEDIATE` makes the compare and
   the write one atomic step. Text records add a three-way merge for edits to different lines.
5. **Append-only history.** Every mutation writes a `record_history` row in the same transaction,
   with before and after snapshots. Restoring an old version writes a new version; history is never
   rewritten.
6. **FTS5 external-content tables with triggers.** Search covers notes (title, body), tasks (title,
   details) and messages (content). Triggers keep the index in sync, and migration 2 backfills the
   index from rows that already existed, which is the data-conversion exercise the brief asks for.
7. **Explicit link rules.** A conversation owns its messages: deleting it hides them and restoring
   it brings back exactly those. A project does not own its items: deleting it leaves them linked,
   and purging it unlinks them via `ON DELETE SET NULL`.
8. **File-level protection, not encryption.** The database is a `0600` file inside a `0700`
   directory. No secrets are stored in it. Encryption at rest is out of scope for a single-user
   local app and is recorded as a follow-up.
9. **Text timestamps.** ISO-8601 UTC strings sort correctly in SQLite, match the observability
   format and need no conversion layer in Python.

## Alternatives considered

### Storage engine

| Option | Why not |
| --- | --- |
| SQLAlchemy 2.0 ORM | Adds a large runtime dependency and a session model for a fixed eight-table schema; the brief's concepts list it as background reading, not a requirement |
| SQLAlchemy + Alembic | Alembic is excellent, but it is a second dependency and a separate CLI for two migrations; the ledger approach here is ~80 lines and testable |
| Peewee | Lighter than SQLAlchemy, still a dependency, still an ORM for a schema the repository layer already abstracts |
| Raw `sqlite3` without repositories | Would leak SQL into every caller and make the link rules impossible to enforce in one place |

### Concurrency rule

| Option | Why not |
| --- | --- |
| Last write wins | Silent data loss; the brief explicitly asks for a justified rule, and this one cannot be defended |
| Database-level locking of whole tables | Blocks the reader during a background job; WAL already allows concurrent readers |
| Automatic field-level merge for every table | Invents semantics for tasks and events; only text has a meaningful merge |
| Optimistic version check + three-way text merge | Chosen: no lost updates, a clear error, and a real merge for the one case where it is useful |

### Deletion

| Option | Why not |
| --- | --- |
| Hard delete immediately | One misclick destroys a year of notes; the scenario explicitly wants recovery |
| Soft delete forever | The database grows without bound and the user cannot see what lingers |
| Soft delete + trash window | Chosen: recoverable for 30 days, then erased, with a preview command |

### History

| Option | Why not |
| --- | --- |
| Audit log of text only | Cannot restore a record, cannot show what changed |
| Event sourcing (state rebuilt from events) | Large change to every query path; the brief asks for history, not event sourcing |
| Snapshot per version in a history table | Chosen: simple to query, simple to restore, bounded by retention |

## Consequences

**Positive**

- No new runtime dependency; the whole layer is stdlib and inspectable.
- Every rule lives in one generic repository, so a new record kind cannot quietly skip history,
  versioning or soft deletion.
- Schema drift is detected on open rather than discovered by a failing query.
- Search, history and retention are testable against temporary databases with no fixtures or mocks
  beyond `tmp_path`.

**Negative**

- Hand-written SQL means the caller must keep migrations and `TableSpec` in step; a column added in
  one place and not the other fails at runtime, though the suite covers every entity kind.
- FTS5 depends on the SQLite build; a Python linked without FTS5 fails migration 2 with an SQLite
  error rather than a friendly message.
- Snapshot history duplicates data; retention bounds it, but a large note edited often is stored
  repeatedly.
- Optimistic conflicts push resolution to the caller; the CLI reports them, but there is no retry
  loop yet.

## Follow-ups

- M3: the HTTP layer reads and writes through these repositories; it must map `ConflictError` to
  `409` and `NotFoundError` to `404`.
- M3: in-flight requests during a migration need a stated behaviour (refuse writes, or wait).
- M4: background jobs use the same optimistic rule; a job that loses a race retries rather than
  overwriting.
- Later: optional encryption at rest, and a `PRAGMA quick_check` on startup.
