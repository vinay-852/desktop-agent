"""Change history and restoring an earlier state."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import NotFoundError
from desktop_assistant.storage import Storage


def test_create_writes_one_history_row(storage: Storage) -> None:
    note = storage.notes.create(title="first", body="body", actor="user")
    history = storage.notes.history(note.id)
    assert len(history) == 1
    entry = history[0]
    assert entry.change_kind == "create"
    assert entry.version == 1
    assert entry.before is None
    assert entry.after is not None and entry.after["title"] == "first"
    assert entry.actor == "user"
    assert entry.changed_at.endswith("Z")


def test_update_history_keeps_before_and_after(storage: Storage) -> None:
    note = storage.notes.create(title="a", body="old")
    storage.notes.update(note.id, expected_version=1, body="new", actor="editor")
    history = storage.notes.history(note.id)
    assert [entry.change_kind for entry in history] == ["create", "update"]
    update = history[-1]
    assert update.before is not None and update.before["body"] == "old"
    assert update.after is not None and update.after["body"] == "new"
    assert update.actor == "editor"


def test_delete_and_restore_are_recorded(storage: Storage) -> None:
    note = storage.notes.create(title="a")
    storage.notes.delete(note.id)
    storage.notes.restore(note.id)
    kinds = [entry.change_kind for entry in storage.notes.history(note.id)]
    assert kinds == ["create", "delete", "restore"]
    deleted = storage.notes.history(note.id)[1]
    assert deleted.after is None


def test_history_is_append_only_across_restores(storage: Storage) -> None:
    note = storage.notes.create(body="v1")
    storage.notes.update(note.id, expected_version=1, body="v2")
    restored = storage.notes.restore_version(note.id, 1)
    assert restored.body == "v1"
    assert restored.version == 3
    history = storage.notes.history(note.id)
    assert [entry.change_kind for entry in history] == ["create", "update", "restore"]
    assert history[-1].before is not None and history[-1].before["body"] == "v2"


def test_restore_version_of_deleted_record_undeletes(storage: Storage) -> None:
    note = storage.notes.create(body="keep")
    storage.notes.delete(note.id)
    assert storage.notes.get(note.id) is None
    restored = storage.notes.restore_version(note.id, 1)
    assert restored.deleted_at is None
    assert storage.notes.get(note.id) is not None


def test_restore_version_unknown_version_is_not_found(storage: Storage) -> None:
    note = storage.notes.create(body="x")
    with pytest.raises(NotFoundError):
        storage.notes.restore_version(note.id, 99)


def test_history_of_missing_record_is_empty(storage: Storage) -> None:
    assert storage.notes.history("note_missing") == []


def test_history_records_the_run_id(storage: Storage) -> None:
    note = storage.notes.create(body="x", run_id="20261215T000000-abcdef")
    assert storage.notes.history(note.id)[0].run_id == "20261215T000000-abcdef"


def test_snapshot_returns_the_state_at_a_version(storage: Storage) -> None:
    note = storage.notes.create(body="one")
    storage.notes.update(note.id, expected_version=1, body="two")
    assert storage.notes.snapshot(note.id, 1)["body"] == "one"
    assert storage.notes.snapshot(note.id, 2)["body"] == "two"
    assert storage.notes.snapshot(note.id, 9) is None


def test_generic_history_and_restore_by_entity_type(storage: Storage) -> None:
    task = storage.tasks.create(title="generic")
    storage.tasks.update(task.id, expected_version=1, title="renamed")
    assert len(storage.history("task", task.id)) == 2
    restored = storage.restore_version("task", task.id, 1)
    assert restored.title == "generic"
    with pytest.raises(ValueError, match="unknown entity type"):
        storage.history("unicorn", task.id)
