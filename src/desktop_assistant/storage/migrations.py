"""Ordered schema migrations for the local SQLite database.

Each migration is a tuple of single SQL statements so the whole migration can run
inside one transaction: SQLite's ``executescript`` would commit first and leave a
half-applied schema behind if a later statement failed.

A migration that cannot be reversed has ``down=None``; ``downgrade`` refuses to
cross it rather than pretending the data is safe.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    """One versioned schema change, applied in order and recorded in the ledger."""

    version: int
    name: str
    up: tuple[str, ...]
    down: tuple[str, ...] | None

    @property
    def checksum(self) -> str:
        """Return a fingerprint of the forward statements to detect edited history."""
        return hashlib.sha256("\n".join(self.up).encode("utf-8")).hexdigest()


_CORE_TABLES = (
    """
    CREATE TABLE projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE tasks (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        details TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'cancelled')),
        priority INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
        due_at TEXT,
        completed_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE events (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL,
        starts_at TEXT NOT NULL,
        ends_at TEXT,
        location TEXT NOT NULL DEFAULT '',
        details TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE notes (
        id TEXT PRIMARY KEY,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        title TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE conversations (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE messages (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
        content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        deleted_with TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE workflows (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        definition TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'archived')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE memories (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        subject TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT,
        version INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE record_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        change_kind TEXT NOT NULL CHECK (change_kind IN ('create', 'update', 'delete', 'restore')),
        changed_at TEXT NOT NULL,
        before_json TEXT,
        after_json TEXT,
        actor TEXT,
        run_id TEXT
    )
    """,
    "CREATE INDEX idx_tasks_project ON tasks(project_id)",
    "CREATE INDEX idx_tasks_status ON tasks(status)",
    "CREATE INDEX idx_tasks_due ON tasks(due_at)",
    "CREATE INDEX idx_tasks_deleted ON tasks(deleted_at)",
    "CREATE INDEX idx_events_project ON events(project_id)",
    "CREATE INDEX idx_events_starts ON events(starts_at)",
    "CREATE INDEX idx_events_deleted ON events(deleted_at)",
    "CREATE INDEX idx_notes_project ON notes(project_id)",
    "CREATE INDEX idx_notes_deleted ON notes(deleted_at)",
    "CREATE INDEX idx_projects_deleted ON projects(deleted_at)",
    "CREATE INDEX idx_conversations_deleted ON conversations(deleted_at)",
    "CREATE INDEX idx_messages_conversation ON messages(conversation_id)",
    "CREATE INDEX idx_messages_deleted ON messages(deleted_at)",
    "CREATE INDEX idx_workflows_deleted ON workflows(deleted_at)",
    "CREATE INDEX idx_memories_kind ON memories(kind)",
    "CREATE INDEX idx_memories_deleted ON memories(deleted_at)",
    "CREATE INDEX idx_history_entity ON record_history(entity_type, entity_id, version)",
    "CREATE INDEX idx_history_changed ON record_history(changed_at)",
)

_CORE_TABLE_NAMES = (
    "record_history",
    "messages",
    "conversations",
    "memories",
    "workflows",
    "notes",
    "events",
    "tasks",
    "projects",
)

# Full-text search is added in a second migration so the backfill below is a real
# data conversion: the index is built from rows that already existed.
_FTS_TABLES = (
    """
    CREATE VIRTUAL TABLE notes_fts USING fts5(
        title, body, content='notes', content_rowid='rowid', tokenize='porter unicode61'
    )
    """,
    """
    CREATE VIRTUAL TABLE tasks_fts USING fts5(
        title, details, content='tasks', content_rowid='rowid', tokenize='porter unicode61'
    )
    """,
    """
    CREATE VIRTUAL TABLE messages_fts USING fts5(
        content, content='messages', content_rowid='rowid', tokenize='porter unicode61'
    )
    """,
)

_FTS_TRIGGERS = (
    """
    CREATE TRIGGER notes_fts_insert AFTER INSERT ON notes BEGIN
        INSERT INTO notes_fts(rowid, title, body) VALUES (new.rowid, new.title, new.body);
    END
    """,
    """
    CREATE TRIGGER notes_fts_delete AFTER DELETE ON notes BEGIN
        INSERT INTO notes_fts(notes_fts, rowid, title, body)
        VALUES ('delete', old.rowid, old.title, old.body);
    END
    """,
    """
    CREATE TRIGGER notes_fts_update AFTER UPDATE ON notes BEGIN
        INSERT INTO notes_fts(notes_fts, rowid, title, body)
        VALUES ('delete', old.rowid, old.title, old.body);
        INSERT INTO notes_fts(rowid, title, body) VALUES (new.rowid, new.title, new.body);
    END
    """,
    """
    CREATE TRIGGER tasks_fts_insert AFTER INSERT ON tasks BEGIN
        INSERT INTO tasks_fts(rowid, title, details) VALUES (new.rowid, new.title, new.details);
    END
    """,
    """
    CREATE TRIGGER tasks_fts_delete AFTER DELETE ON tasks BEGIN
        INSERT INTO tasks_fts(tasks_fts, rowid, title, details)
        VALUES ('delete', old.rowid, old.title, old.details);
    END
    """,
    """
    CREATE TRIGGER tasks_fts_update AFTER UPDATE ON tasks BEGIN
        INSERT INTO tasks_fts(tasks_fts, rowid, title, details)
        VALUES ('delete', old.rowid, old.title, old.details);
        INSERT INTO tasks_fts(rowid, title, details) VALUES (new.rowid, new.title, new.details);
    END
    """,
    """
    CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
    END
    """,
    """
    CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content)
        VALUES ('delete', old.rowid, old.content);
    END
    """,
    """
    CREATE TRIGGER messages_fts_update AFTER UPDATE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content)
        VALUES ('delete', old.rowid, old.content);
        INSERT INTO messages_fts(rowid, content) VALUES (new.rowid, new.content);
    END
    """,
)

_FTS_BACKFILL = (
    "INSERT INTO notes_fts(rowid, title, body) SELECT rowid, title, body FROM notes",
    "INSERT INTO tasks_fts(rowid, title, details) SELECT rowid, title, details FROM tasks",
    "INSERT INTO messages_fts(rowid, content) SELECT rowid, content FROM messages",
)

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="core schema",
        up=_CORE_TABLES,
        down=tuple(f"DROP TABLE {name}" for name in _CORE_TABLE_NAMES),
    ),
    Migration(
        version=2,
        name="full-text search",
        up=_FTS_TABLES + _FTS_TRIGGERS + _FTS_BACKFILL,
        down=(
            "DROP TRIGGER notes_fts_insert",
            "DROP TRIGGER notes_fts_delete",
            "DROP TRIGGER notes_fts_update",
            "DROP TRIGGER tasks_fts_insert",
            "DROP TRIGGER tasks_fts_delete",
            "DROP TRIGGER tasks_fts_update",
            "DROP TRIGGER messages_fts_insert",
            "DROP TRIGGER messages_fts_delete",
            "DROP TRIGGER messages_fts_update",
            "DROP TABLE notes_fts",
            "DROP TABLE tasks_fts",
            "DROP TABLE messages_fts",
        ),
    ),
    Migration(
        version=3,
        name="recurrence and idempotency",
        up=(
            "ALTER TABLE events ADD COLUMN series_id TEXT",
            "ALTER TABLE events ADD COLUMN recurrence_rule TEXT",
            "ALTER TABLE events ADD COLUMN original_start TEXT",
            "ALTER TABLE events ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0",
            "CREATE INDEX idx_events_series ON events(series_id)",
            """
            CREATE TABLE idempotency_keys (
                key TEXT PRIMARY KEY,
                request_hash TEXT NOT NULL,
                status INTEGER NOT NULL,
                body TEXT NOT NULL,
                headers TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at)",
        ),
        down=(
            "DROP INDEX idx_idempotency_expires",
            "DROP TABLE idempotency_keys",
            "DROP INDEX idx_events_series",
            "ALTER TABLE events DROP COLUMN cancelled",
            "ALTER TABLE events DROP COLUMN original_start",
            "ALTER TABLE events DROP COLUMN recurrence_rule",
            "ALTER TABLE events DROP COLUMN series_id",
        ),
    ),
    Migration(
        version=4,
        name="jobs, schedules, uploads and cache",
        up=(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'running', 'succeeded', 'failed',
                                      'dead', 'cancelled')),
                priority INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 5,
                run_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                lease_expires_at TEXT,
                worker_id TEXT,
                cancel_requested INTEGER NOT NULL DEFAULT 0,
                progress REAL NOT NULL DEFAULT 0,
                result TEXT,
                last_error TEXT,
                idempotency_key TEXT
            )
            """,
            "CREATE INDEX idx_jobs_ready ON jobs(status, run_at)",
            "CREATE INDEX idx_jobs_kind ON jobs(kind)",
            "CREATE UNIQUE INDEX idx_jobs_idempotency ON jobs(idempotency_key) "
            "WHERE idempotency_key IS NOT NULL",
            """
            CREATE TABLE job_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                attempt INTEGER NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                duration_ms REAL,
                error TEXT
            )
            """,
            "CREATE INDEX idx_job_runs_job ON job_runs(job_id, attempt)",
            """
            CREATE TABLE schedules (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                priority INTEGER NOT NULL DEFAULT 0,
                at TEXT,
                rule TEXT,
                timezone TEXT NOT NULL DEFAULT 'UTC',
                next_run_at TEXT NOT NULL,
                last_run_at TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                catch_up TEXT NOT NULL DEFAULT 'run_late'
                    CHECK (catch_up IN ('run_late', 'drop', 'merge')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_schedules_due ON schedules(enabled, next_run_at)",
            """
            CREATE TABLE uploads (
                id TEXT PRIMARY KEY,
                workspace TEXT NOT NULL,
                path TEXT NOT NULL,
                declared_size INTEGER NOT NULL,
                sha256 TEXT,
                received INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'completed', 'cancelled')),
                content_type TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            "CREATE INDEX idx_uploads_status ON uploads(status)",
            """
            CREATE TABLE cache_entries (
                key TEXT PRIMARY KEY,
                namespace TEXT NOT NULL DEFAULT '',
                value TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_cache_expiry ON cache_entries(expires_at)",
            "CREATE INDEX idx_cache_namespace ON cache_entries(namespace)",
        ),
        down=(
            "DROP INDEX idx_cache_namespace",
            "DROP INDEX idx_cache_expiry",
            "DROP TABLE cache_entries",
            "DROP INDEX idx_uploads_status",
            "DROP TABLE uploads",
            "DROP INDEX idx_schedules_due",
            "DROP TABLE schedules",
            "DROP INDEX idx_job_runs_job",
            "DROP TABLE job_runs",
            "DROP INDEX idx_jobs_idempotency",
            "DROP INDEX idx_jobs_kind",
            "DROP INDEX idx_jobs_ready",
            "DROP TABLE jobs",
        ),
    ),
    Migration(
        version=5,
        name="models, model calls and runtime settings",
        up=(
            """
            CREATE TABLE models (
                name TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                model_id TEXT NOT NULL,
                base_url TEXT NOT NULL DEFAULT '',
                input_price REAL NOT NULL DEFAULT 0,
                output_price REAL NOT NULL DEFAULT 0,
                context_window INTEGER NOT NULL DEFAULT 0,
                strength INTEGER NOT NULL DEFAULT 3 CHECK (strength BETWEEN 1 AND 5),
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_models_provider ON models(provider)",
            """
            CREATE TABLE llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT,
                conversation_id TEXT,
                assistant TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT '',
                attempt INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL CHECK (status IN ('ok', 'failed')),
                error_kind TEXT,
                error TEXT,
                tokens_in INTEGER NOT NULL DEFAULT 0,
                tokens_out INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0,
                duration_ms REAL,
                usage_estimated INTEGER NOT NULL DEFAULT 0,
                request_text TEXT,
                response_text TEXT,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_llm_calls_created ON llm_calls(created_at)",
            "CREATE INDEX idx_llm_calls_model ON llm_calls(model)",
            "CREATE INDEX idx_llm_calls_conversation ON llm_calls(conversation_id)",
            """
            CREATE TABLE runtime_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
        down=(
            "DROP TABLE runtime_settings",
            "DROP INDEX idx_llm_calls_conversation",
            "DROP INDEX idx_llm_calls_model",
            "DROP INDEX idx_llm_calls_created",
            "DROP TABLE llm_calls",
            "DROP INDEX idx_models_provider",
            "DROP TABLE models",
        ),
    ),
    Migration(
        version=6,
        name="knowledge documents, chunks and evaluation",
        up=(
            "ALTER TABLE models ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'",
            "CREATE INDEX idx_models_kind ON models(kind)",
            """
            CREATE TABLE documents (
                id TEXT PRIMARY KEY,
                workspace TEXT NOT NULL,
                path TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT 'text',
                content_hash TEXT NOT NULL DEFAULT '',
                size INTEGER NOT NULL DEFAULT 0,
                mtime TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'indexed'
                    CHECK (status IN ('indexed', 'skipped', 'error')),
                error TEXT,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                indexed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE UNIQUE INDEX idx_documents_path ON documents(workspace, path)",
            "CREATE INDEX idx_documents_status ON documents(status)",
            """
            CREATE TABLE chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                ordinal INTEGER NOT NULL,
                text TEXT NOT NULL,
                start_offset INTEGER NOT NULL DEFAULT 0,
                end_offset INTEGER NOT NULL DEFAULT 0,
                embedding TEXT,
                embedding_model TEXT NOT NULL DEFAULT '',
                tokens INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_chunks_document ON chunks(document_id, ordinal)",
            """
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                text, content='chunks', content_rowid='id', tokenize='porter unicode61'
            )
            """,
            """
            CREATE TRIGGER chunks_fts_insert AFTER INSERT ON chunks BEGIN
                INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
            END
            """,
            """
            CREATE TRIGGER chunks_fts_delete AFTER DELETE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
            END
            """,
            """
            CREATE TRIGGER chunks_fts_update AFTER UPDATE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
                INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
            END
            """,
            """
            CREATE TABLE contradictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                document_a TEXT NOT NULL,
                chunk_a INTEGER NOT NULL,
                document_b TEXT NOT NULL,
                chunk_b INTEGER NOT NULL,
                explanation TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'dismissed')),
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_contradictions_status ON contradictions(status)",
            """
            CREATE TABLE eval_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                expected_paths TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE eval_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ran_at TEXT NOT NULL,
                k INTEGER NOT NULL,
                questions INTEGER NOT NULL,
                recall REAL NOT NULL,
                mrr REAL NOT NULL,
                details TEXT NOT NULL DEFAULT '[]'
            )
            """,
        ),
        down=(
            "DROP TABLE eval_runs",
            "DROP TABLE eval_questions",
            "DROP INDEX idx_contradictions_status",
            "DROP TABLE contradictions",
            "DROP TRIGGER chunks_fts_update",
            "DROP TRIGGER chunks_fts_delete",
            "DROP TRIGGER chunks_fts_insert",
            "DROP TABLE chunks_fts",
            "DROP INDEX idx_chunks_document",
            "DROP TABLE chunks",
            "DROP INDEX idx_documents_status",
            "DROP INDEX idx_documents_path",
            "DROP TABLE documents",
            "DROP INDEX idx_models_kind",
            "ALTER TABLE models DROP COLUMN kind",
        ),
    ),
    Migration(
        version=7,
        name="durable workflow runs and memory provenance",
        up=(
            "ALTER TABLE memories ADD COLUMN confidence REAL NOT NULL DEFAULT 0.7",
            "ALTER TABLE memories ADD COLUMN source_type TEXT NOT NULL DEFAULT 'user'",
            "ALTER TABLE memories ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE memories ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE memories ADD COLUMN status TEXT NOT NULL DEFAULT 'active'",
            "ALTER TABLE memories ADD COLUMN last_confirmed_at TEXT",
            "ALTER TABLE memories ADD COLUMN supersedes_id TEXT",
            "CREATE INDEX idx_memories_fingerprint ON memories(fingerprint)",
            "CREATE INDEX idx_memories_status ON memories(status)",
            """
            CREATE TABLE memory_conflicts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_a TEXT NOT NULL,
                memory_b TEXT NOT NULL,
                explanation TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'resolved')),
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_memory_conflicts_status ON memory_conflicts(status)",
            """
            CREATE TABLE workflow_runs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                thread_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'running', 'paused', 'succeeded',
                                      'failed', 'cancelled')),
                input TEXT NOT NULL DEFAULT '{}',
                result TEXT,
                error TEXT,
                partial INTEGER NOT NULL DEFAULT 0,
                parent_id TEXT,
                branch_of_step INTEGER,
                pause_requested INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                finished_at TEXT
            )
            """,
            "CREATE INDEX idx_workflow_runs_kind ON workflow_runs(kind, created_at)",
            "CREATE INDEX idx_workflow_runs_status ON workflow_runs(status)",
            """
            CREATE TABLE workflow_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                node TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'ok',
                error TEXT,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_workflow_steps_run ON workflow_steps(run_id, seq)",
        ),
        down=(
            "DROP INDEX idx_workflow_steps_run",
            "DROP TABLE workflow_steps",
            "DROP INDEX idx_workflow_runs_status",
            "DROP INDEX idx_workflow_runs_kind",
            "DROP TABLE workflow_runs",
            "DROP INDEX idx_memory_conflicts_status",
            "DROP TABLE memory_conflicts",
            "DROP INDEX idx_memories_status",
            "DROP INDEX idx_memories_fingerprint",
            "ALTER TABLE memories DROP COLUMN supersedes_id",
            "ALTER TABLE memories DROP COLUMN last_confirmed_at",
            "ALTER TABLE memories DROP COLUMN status",
            "ALTER TABLE memories DROP COLUMN fingerprint",
            "ALTER TABLE memories DROP COLUMN source_ref",
            "ALTER TABLE memories DROP COLUMN source_type",
            "ALTER TABLE memories DROP COLUMN confidence",
        ),
    ),
    Migration(
        version=8,
        name="approvals, audit log, alerts and PII map",
        up=(
            """
            CREATE TABLE approvals (
                id TEXT PRIMARY KEY,
                assistant TEXT NOT NULL,
                action TEXT NOT NULL,
                args TEXT NOT NULL DEFAULT '{}',
                reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'rejected', 'expired')),
                conversation_id TEXT,
                result TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT
            )
            """,
            "CREATE INDEX idx_approvals_status ON approvals(status, created_at)",
            """
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seq INTEGER NOT NULL UNIQUE,
                at TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'system',
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                outcome TEXT NOT NULL DEFAULT 'ok',
                detail TEXT NOT NULL DEFAULT '{}',
                prev_hash TEXT NOT NULL,
                hash TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_audit_at ON audit_log(at)",
            """
            CREATE TABLE alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                message TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'acknowledged')),
                created_at TEXT NOT NULL,
                acknowledged_at TEXT
            )
            """,
            "CREATE INDEX idx_alerts_status ON alerts(status)",
            """
            CREATE TABLE pii_map (
                conversation_id TEXT NOT NULL,
                token TEXT NOT NULL,
                value TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (conversation_id, token)
            )
            """,
        ),
        down=(
            "DROP TABLE pii_map",
            "DROP INDEX idx_alerts_status",
            "DROP TABLE alerts",
            "DROP INDEX idx_audit_at",
            "DROP TABLE audit_log",
            "DROP INDEX idx_approvals_status",
            "DROP TABLE approvals",
        ),
    ),
    Migration(
        version=9,
        name="pinned notes",
        up=("ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0",),
        down=("ALTER TABLE notes DROP COLUMN pinned",),
    ),
    Migration(
        version=10,
        name="workflow definitions and versions",
        up=(
            """
            CREATE TABLE workflow_definitions (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                current_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE workflow_versions (
                definition_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                definition TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (definition_id, version)
            )
            """,
            "CREATE INDEX idx_workflow_versions_definition ON workflow_versions(definition_id, version)",
        ),
        down=(
            "DROP INDEX idx_workflow_versions_definition",
            "DROP TABLE workflow_versions",
            "DROP TABLE workflow_definitions",
        ),
    ),
    Migration(
        version=11,
        name="custom assistants",
        up=(
            """
            CREATE TABLE assistants (
                name TEXT PRIMARY KEY,
                description TEXT NOT NULL DEFAULT '',
                instructions TEXT NOT NULL DEFAULT '',
                tools TEXT NOT NULL DEFAULT '[]',
                access TEXT NOT NULL DEFAULT 'read',
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
        down=("DROP TABLE assistants",),
    ),
)

LATEST_VERSION = MIGRATIONS[-1].version
