"""Schema migrations: ordering, rollback, ledger integrity and FTS availability."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from desktop_assistant.errors import SchemaError
from desktop_assistant.storage import Storage
from desktop_assistant.storage.database import Database
from desktop_assistant.storage.migrations import LATEST_VERSION, MIGRATIONS


def test_migrations_apply_in_order_and_record_checksums(storage: Storage) -> None:
    status = storage.schema_status()
    assert [entry.version for entry in status] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    assert not any(entry.pending for entry in status)
    rows = (
        storage.db.connection()
        .execute("SELECT version, checksum FROM schema_migrations ORDER BY version")
        .fetchall()
    )
    assert [row["version"] for row in rows] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    assert [row["checksum"] for row in rows] == [migration.checksum for migration in MIGRATIONS]


def test_core_tables_and_full_text_tables_exist(storage: Storage) -> None:
    names = {
        row[0]
        for row in storage.db.connection().execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
        )
    }
    assert {
        "projects",
        "tasks",
        "events",
        "notes",
        "conversations",
        "messages",
        "workflows",
        "memories",
        "record_history",
        "notes_fts",
        "tasks_fts",
        "messages_fts",
    } <= names


def test_wal_foreign_keys_and_file_permissions(data_dir: Path) -> None:
    with Storage.open(data_dir) as storage:
        conn = storage.db.connection()
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert (storage.db.path.stat().st_mode & 0o777) == 0o600


def test_downgrade_to_zero_then_migrate_again(data_dir: Path) -> None:
    with Storage.open(data_dir) as storage:
        undone = storage.downgrade(0)
        assert [migration.version for migration in undone] == [11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
        assert all(entry.pending for entry in storage.schema_status())
        names = {
            row[0]
            for row in storage.db.connection().execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "notes" not in names and "notes_fts" not in names
        assert [migration.version for migration in storage.migrate()] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
        assert not any(entry.pending for entry in storage.schema_status())


def test_downgrade_one_step_keeps_core_schema(storage: Storage) -> None:
    storage.notes.create(title="kept", body="still here")
    storage.downgrade(1)
    assert "notes_fts" not in {
        row[0]
        for row in storage.db.connection().execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert storage.notes.count() == 1
    storage.migrate()
    assert [hit.title for hit in storage.search("kept")] == ["kept"]


def test_edited_ledger_checksum_is_rejected(storage: Storage) -> None:
    storage.db.connection().execute(
        "UPDATE schema_migrations SET checksum = 'tampered' WHERE version = 1"
    )
    with pytest.raises(SchemaError, match="edited after it was applied"):
        storage.migrate()


def test_unknown_ledger_version_is_rejected(storage: Storage) -> None:
    storage.db.connection().execute(
        "INSERT INTO schema_migrations (version, name, checksum, applied_at) "
        "VALUES (99, 'from the future', 'x', '2026-01-01T00:00:00.000Z')"
    )
    with pytest.raises(SchemaError, match="does not know"):
        storage.migrate()


def test_unknown_target_version_is_rejected(storage: Storage) -> None:
    with pytest.raises(SchemaError):
        storage.migrate(LATEST_VERSION + 1)
    with pytest.raises(SchemaError):
        storage.downgrade(LATEST_VERSION + 1)


def test_migrate_is_idempotent(storage: Storage) -> None:
    assert storage.migrate() == []
    assert storage.migrate(1) == []


def test_integrity_check_reports_ok(storage: Storage) -> None:
    assert storage.db.integrity() == "ok"


def test_database_reopens_existing_schema(data_dir: Path) -> None:
    with Storage.open(data_dir) as first:
        note = first.notes.create(title="durable", body="survives reopen")
    with Storage.open(data_dir) as second:
        assert second.notes.require(note.id).body == "survives reopen"
        assert second.db.pending() == []


def test_database_requires_migration_to_be_called(data_dir: Path) -> None:
    db = Database(data_dir / "raw.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.connection().execute("SELECT * FROM notes").fetchall()
        assert [migration.version for migration in db.migrate()] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
        assert db.connection().execute("SELECT * FROM notes").fetchall() == []
    finally:
        db.close()
