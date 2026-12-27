"""The ``db`` command group and the database check in ``doctor``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from desktop_assistant.cli import main
from desktop_assistant.storage import Storage


def _run(capsys: pytest.CaptureFixture[str], *argv: str, data_dir: Path) -> tuple[int, str, str]:
    code = main(["--data-dir", str(data_dir), *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_db_status_reports_schema(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    Storage.open(data_dir).close()
    code, out, _ = _run(capsys, "db", "status", data_dir=data_dir)
    assert code == 0
    assert "schema version: 11 (latest 11)" in out
    assert "core schema" in out and "full-text search" in out


def test_db_status_reports_pending_on_a_fresh_database(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code, out, _ = _run(capsys, "db", "status", data_dir=data_dir)
    assert code == 0
    assert "schema version: 0 (latest 11)" in out
    assert "core schema          pending" in out
    assert "full-text search     pending" in out


def test_db_migrate_is_idempotent(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    Storage.open(data_dir).close()
    code, out, _ = _run(capsys, "db", "migrate", data_dir=data_dir)
    assert code == 0
    assert "up to date" in out


def test_db_downgrade_requires_confirmation(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    Storage.open(data_dir).close()
    code, _, err = _run(capsys, "db", "downgrade", "--to", "0", data_dir=data_dir)
    assert code == 2
    assert "--yes" in err


def test_db_downgrade_with_confirmation(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    Storage.open(data_dir).close()
    code, out, _ = _run(capsys, "db", "downgrade", "--to", "1", "--yes", data_dir=data_dir)
    assert code == 0
    assert "reversed 2 full-text search" in out
    code, out, _ = _run(capsys, "db", "migrate", data_dir=data_dir)
    assert code == 0 and "applied 2 full-text search" in out


def test_db_search_prints_hits(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    with Storage.open(data_dir) as storage:
        storage.notes.create(title="Flight", body="lands after midnight")
    code, out, _ = _run(capsys, "db", "search", "midnight", data_dir=data_dir)
    assert code == 0
    assert "note" in out and "Flight" in out


def test_db_search_reports_no_match(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    Storage.open(data_dir).close()
    code, out, _ = _run(capsys, "db", "search", "absent", data_dir=data_dir)
    assert code == 0
    assert "no matches" in out


def test_db_history_and_restore(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    with Storage.open(data_dir) as storage:
        note = storage.notes.create(title="v1", body="first")
        storage.notes.update(note.id, expected_version=1, body="second")
    code, out, _ = _run(capsys, "db", "history", "note", note.id, data_dir=data_dir)
    assert code == 0
    assert "v1" in out and "create" in out
    assert "v2" in out and "update" in out and "body" in out

    code, out, _ = _run(
        capsys, "db", "restore", "note", note.id, "--from-version", "1", data_dir=data_dir
    )
    assert code == 0
    assert "as version 3" in out
    with Storage.open(data_dir) as storage:
        assert storage.notes.require(note.id).body == "first"


def test_db_history_of_missing_record(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    Storage.open(data_dir).close()
    code, out, _ = _run(capsys, "db", "history", "note", "note_missing", data_dir=data_dir)
    assert code == 0
    assert "no history" in out


def test_db_retention_previews_and_applies(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    with Storage.open(data_dir) as storage:
        note = storage.notes.create(title="Old")
        storage.notes.delete(note.id)
        old = (
            (datetime.now(UTC) - timedelta(days=60))
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        storage.db.connection().execute(
            "UPDATE notes SET deleted_at = ? WHERE id = ?", (old, note.id)
        )
    code, out, _ = _run(capsys, "db", "retention", data_dir=data_dir)
    assert code == 0
    assert "would erase 1 records deleted" in out
    assert "nothing was erased" in out
    with Storage.open(data_dir) as storage:
        assert storage.notes.count(include_deleted=True) == 1

    code, out, _ = _run(capsys, "db", "retention", "--apply", data_dir=data_dir)
    assert code == 0
    assert "erased 1 records deleted" in out
    with Storage.open(data_dir) as storage:
        assert storage.notes.count(include_deleted=True) == 0


def test_doctor_reports_the_database(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    code = main(["--data-dir", str(data_dir), "doctor"])
    out = capsys.readouterr().out
    assert code == 0
    assert "database" in out and "schema 11" in out


def test_db_status_json_is_not_offered(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    code, _, err = _run(capsys, "db", "status", "--json", data_dir=data_dir)
    assert code == 2
    assert "unrecognized arguments" in err
