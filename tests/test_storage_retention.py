"""Retention: previews, erasure, run pruning and the plain-language descriptions."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage import Storage
from desktop_assistant.storage.retention import RetentionPolicy

LATER = datetime.now(UTC) + timedelta(days=90)


def _age_deleted(storage: Storage, table: str, entity_id: str, days: int = 60) -> None:
    stamp = (
        (datetime.now(UTC) - timedelta(days=days))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    storage.db.connection().execute(
        f"UPDATE {table} SET deleted_at = ? WHERE id = ?", (stamp, entity_id)
    )


def test_preview_reports_counts_without_erasing(storage: Storage, data_dir: Path) -> None:
    note = storage.notes.create(title="Old")
    storage.notes.delete(note.id)
    _age_deleted(storage, "notes", note.id)
    actions = RetentionPolicy().actions(storage.db, data_dir, now=LATER)
    deleted = next(action for action in actions if action.category == "deleted records")
    assert deleted.count == 1
    assert "already hidden from the app" in deleted.description
    assert storage.notes.get(note.id, include_deleted=True) is not None


def test_apply_erases_only_expired_trash(storage: Storage, data_dir: Path) -> None:
    old = storage.notes.create(title="Old")
    recent = storage.notes.create(title="Recent")
    storage.notes.delete(old.id)
    storage.notes.delete(recent.id)
    _age_deleted(storage, "notes", old.id, days=60)
    _age_deleted(storage, "notes", recent.id, days=1)
    applied = RetentionPolicy().apply(storage.db, data_dir, now=datetime.now(UTC))
    removed = next(action for action in applied if action.category == "deleted records")
    assert removed.count == 1
    assert storage.notes.get(old.id, include_deleted=True) is None
    assert storage.notes.get(recent.id, include_deleted=True) is not None


def test_live_records_are_never_erased(storage: Storage, data_dir: Path) -> None:
    note = storage.notes.create(title="Alive")
    RetentionPolicy().apply(storage.db, data_dir, now=LATER)
    assert storage.notes.get(note.id) is not None


def test_history_is_pruned_by_age(storage: Storage, data_dir: Path) -> None:
    note = storage.notes.create(title="History")
    storage.notes.update(note.id, expected_version=1, body="changed")
    old = (
        (datetime.now(UTC) - timedelta(days=400))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    storage.db.connection().execute(
        "UPDATE record_history SET changed_at = ? WHERE entity_id = ?", (old, note.id)
    )
    applied = RetentionPolicy().apply(storage.db, data_dir, now=LATER)
    pruned = next(action for action in applied if action.category == "change history")
    assert pruned.count == 2
    assert storage.notes.history(note.id) == []
    assert storage.notes.require(note.id).body == "changed"


def test_observability_runs_are_pruned(storage: Storage, data_dir: Path) -> None:
    runs = data_dir / "observability" / "runs"
    for run_id, started in (
        ("old-run", (datetime.now(UTC) - timedelta(days=90)).isoformat().replace("+00:00", "Z")),
        ("new-run", utc_now_iso()),
    ):
        run_dir = runs / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "run.json").write_text(
            json.dumps({"run_id": run_id, "started_at": started}), encoding="utf-8"
        )
    applied = RetentionPolicy().apply(storage.db, data_dir, now=datetime.now(UTC))
    pruned = next(action for action in applied if action.category == "observability runs")
    assert pruned.count == 1
    assert not (runs / "old-run").exists()
    assert (runs / "new-run").exists()


def test_unreadable_run_metadata_is_skipped(storage: Storage, data_dir: Path) -> None:
    broken = data_dir / "observability" / "runs" / "broken"
    broken.mkdir(parents=True)
    (broken / "run.json").write_text("not json", encoding="utf-8")
    actions = RetentionPolicy().actions(storage.db, data_dir, now=LATER)
    runs = next(action for action in actions if action.category == "observability runs")
    assert runs.count == 0
    assert broken.exists()


def test_retention_windows_come_from_the_policy(storage: Storage, data_dir: Path) -> None:
    note = storage.notes.create(title="x")
    storage.notes.delete(note.id)
    _age_deleted(storage, "notes", note.id, days=10)
    moment = datetime.now(UTC)
    lenient = RetentionPolicy(trash_days=30).actions(storage.db, data_dir, now=moment)
    strict = RetentionPolicy(trash_days=7).actions(storage.db, data_dir, now=moment)
    assert next(a.count for a in lenient if a.category == "deleted records") == 0
    assert next(a.count for a in strict if a.category == "deleted records") == 1


def test_purged_conversation_takes_its_messages_with_it(storage: Storage, data_dir: Path) -> None:
    conversation = storage.conversations.create(title="Old chat")
    message = storage.messages.create(conversation_id=conversation.id, role="user", content="bye")
    storage.conversations.delete(conversation.id)
    _age_deleted(storage, "conversations", conversation.id)
    RetentionPolicy().apply(storage.db, data_dir, now=LATER)
    assert storage.messages.get(message.id, include_deleted=True) is None
