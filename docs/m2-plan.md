# M2 - Data layer: plan

**Scope.** M2 gives the assistant lasting local storage behind a repository interface: eight record
kinds, reversible schema migrations, full-text search, append-only history with restore, a stated
rule for two writers, and retention that can be previewed. It is not the product: still no HTTP
surface, no model calls and no network activity.

## Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| A migration half-applies and leaves an unusable database | Medium | High | Every migration is a list of statements run inside one `BEGIN IMMEDIATE`; the ledger row is written in the same transaction, so a failure rolls the schema back |
| An edited migration silently diverges from deployed databases | Medium | High | The ledger stores a SHA-256 of each migration's statements; a mismatch is refused with "add a new migration instead" |
| Two writers overwrite each other | High | High | Every row carries `version`; updates take `expected_version` and fail with `ConflictError` instead of guessing. Text records offer a three-way merge for non-overlapping edits |
| A delete surprises the user by taking unrelated records with it | Medium | High | Link rules are explicit and tested: a conversation hides its messages, a project never deletes its items, purging a project only unlinks |
| Retention erases data the user still wanted | Low | High | Only trash, history and run traces expire; live user content is never age-erased; `db retention` previews counts before `--apply` |
| Search returns deleted or stale records | Medium | Medium | FTS5 is kept in sync by triggers and every query joins on `deleted_at IS NULL` |
| SQLite locked by a second writer | Medium | Medium | WAL mode, a 5 s busy timeout, `BEGIN IMMEDIATE` for writes, one connection per thread |
| A restore destroys the audit trail | Low | High | Restoring writes a new version; history is append-only and never rewritten |
| The database file is readable by other users | Low | High | Data directory `0700`, database file `0600`, no secrets stored in it at all |

## Assumptions

1. Storage is the standard-library `sqlite3` module; no ORM and no migration framework. SQLite is embedded and local, which is what the brief allows.
2. The database lives at `<data_dir>/assistant.db`, beside the M1 logs and run traces.
3. Timestamps are ISO-8601 UTC strings with milliseconds, so they sort lexicographically and match the observability format.
4. Record ids are prefixed (`tsk_`, `note_`, `conv_`...) plus 16 random hex characters: readable in a log, short enough not to look like a credential to the redactor.
5. Every record has `version`, `created_at`, `updated_at` and `deleted_at`. Deletion is soft by default; nothing is erased until retention runs.
6. Link rules: `messages` belong to `conversations` (`ON DELETE CASCADE`, and a soft delete hides them together); `tasks`, `events` and `notes` may belong to a `project` (`ON DELETE SET NULL`), and deleting a project leaves them in place and linked.
7. Concurrent writers: optimistic concurrency on `version`. There is no last-write-wins and no automatic field merge. Notes additionally offer `update_merged`, which combines edits to different lines and refuses overlapping ones with marked text.
8. History is append-only: `create`, `update`, `delete`, `restore`, each carrying the before and after snapshots. `restore_version` reapplies an old state as a new version.
9. Schema changes are ordered migrations with an `up` and, where honest, a `down`. Reversal below a version that cannot be reversed is refused rather than faked.
10. Full-text search uses FTS5 external-content tables kept in sync by triggers, added in migration 2 with a backfill of existing rows.
11. Retention: trash 30 days, history 365 days, observability runs 30 days. Live content never expires by age. Windows come from settings and can be previewed.
12. Single process, multiple threads. Each thread gets its own connection; no connection is shared between threads.

## What the brief does not tell us

- **What does deleting a project do?** Nothing to its items. They keep pointing at the archived project; purging the project sets their `project_id` to NULL. This is the least destructive reading of "what happens to linked items".
- **Should a conversation delete its messages?** Yes, but softly: they are hidden with it and restored with it. Messages deleted separately stay deleted.
- **Which writer wins?** Neither automatically. The second writer gets a conflict and decides; text can be merged when edits do not overlap.
- **What does "restore an earlier state" mean?** Reapply the old values as a new version. History is not rewound, so the restore itself is auditable.
- **How long is data kept?** User content forever; only trash, history and traces expire. The user can change the windows and preview the effect.
- **Can the schema go backwards?** Yes, with `--yes`. Reversal drops the objects it added, which erases the rows in them; the CLI refuses without explicit confirmation.
- **Is the database encrypted?** No. It sits in a `0700` directory as a `0600` file, and the assistant stores no secrets in it.

## Definition of done

- [x] `uv run pytest` covers migrations up/down, checksum drift, CRUD, optimistic conflicts, history, restore, search, link rules, merge, retention and concurrent writers, all against temporary databases.
- [x] `uv run ruff check .` is clean.
- [x] `uv run desktop-assistant db status` reports schema version 2 with both migrations applied.
- [x] `uv run desktop-assistant db migrate` is idempotent and `db downgrade --to 1 --yes` reverses only the search migration.
- [x] `uv run desktop-assistant db search <word>` returns notes, tasks and messages, and never a deleted record.
- [x] `uv run desktop-assistant db history note <id>` shows every version, and `db restore` reapplies one as a new version.
- [x] `uv run desktop-assistant db retention` previews what would expire and erases nothing without `--apply`.
- [x] `uv run desktop-assistant doctor` reports the database path, schema version and row counts.
- [x] `git status --short` shows no database file, no data directory and no secret material.

## Out of scope for M2

- HTTP API and the single local token (M3).
- Background jobs and streaming (M4).
- LLM clients and prompts (M5).
- Encryption at rest, multi-user access and remote sync.
