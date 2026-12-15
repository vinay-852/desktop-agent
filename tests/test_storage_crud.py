"""Repository behaviour: CRUD, validation, optimistic concurrency and JSON fields."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import ConflictError, NotFoundError, StorageError
from desktop_assistant.storage import Storage


def test_create_returns_a_complete_record(storage: Storage) -> None:
    task = storage.tasks.create(title="Water plants")
    assert task.id.startswith("tsk_")
    assert task.status == "open"
    assert task.priority == 3
    assert task.details == ""
    assert task.due_at is None and task.completed_at is None
    assert task.deleted_at is None
    assert task.version == 1
    assert task.created_at == task.updated_at


def test_create_rejects_missing_required_fields(storage: Storage) -> None:
    with pytest.raises(ValueError, match="title"):
        storage.tasks.create(details="no title")


def test_create_rejects_unknown_fields(storage: Storage) -> None:
    with pytest.raises(ValueError, match="no field"):
        storage.tasks.create(title="x", colour="red")


def test_foreign_key_must_exist(storage: Storage) -> None:
    with pytest.raises(StorageError, match="does not exist"):
        storage.tasks.create(title="orphan", project_id="prj_missing")


def test_check_constraint_is_reported(storage: Storage) -> None:
    with pytest.raises(StorageError, match="rejected by the database"):
        storage.tasks.create(title="bad status", status="nonsense")


def test_get_and_require(storage: Storage) -> None:
    note = storage.notes.create(title="t", body="b")
    assert storage.notes.get(note.id) == note
    assert storage.notes.get("note_missing") is None
    with pytest.raises(NotFoundError, match="does not exist"):
        storage.notes.require("note_missing")


def test_list_filters_orders_and_paginates(storage: Storage) -> None:
    for index in range(5):
        storage.tasks.create(title=f"task {index}", priority=index + 1)
    assert storage.tasks.count() == 5
    assert [
        task.priority for task in storage.tasks.list(order_by="priority", descending=False)
    ] == [
        1,
        2,
        3,
        4,
        5,
    ]
    page = storage.tasks.list(order_by="priority", descending=False, limit=2, offset=2)
    assert [task.priority for task in page] == [3, 4]
    assert storage.tasks.count(priority=2) == 1
    with pytest.raises(ValueError, match="cannot order"):
        storage.tasks.list(order_by="title; DROP TABLE tasks")


def test_update_bumps_version_and_only_named_fields(storage: Storage) -> None:
    task = storage.tasks.create(title="Ship it", details="keep me")
    updated = storage.tasks.update(task.id, expected_version=1, status="done")
    assert updated.version == 2
    assert updated.status == "done"
    assert updated.details == "keep me"
    assert updated.created_at == task.created_at


def test_update_without_changes_is_a_noop(storage: Storage) -> None:
    task = storage.tasks.create(title="Same")
    assert storage.tasks.update(task.id).version == 1


def test_stale_version_raises_conflict(storage: Storage) -> None:
    task = storage.tasks.create(title="Race")
    storage.tasks.update(task.id, expected_version=1, title="first")
    with pytest.raises(ConflictError) as caught:
        storage.tasks.update(task.id, expected_version=1, title="second")
    assert caught.value.expected == 1
    assert caught.value.actual == 2
    assert "reload the record" in str(caught.value)


def test_update_rejects_unknown_field(storage: Storage) -> None:
    task = storage.tasks.create(title="x")
    with pytest.raises(ValueError, match="no field"):
        storage.tasks.update(task.id, colour="red")


def test_update_of_deleted_record_is_not_found(storage: Storage) -> None:
    note = storage.notes.create(title="gone")
    storage.notes.delete(note.id)
    with pytest.raises(NotFoundError):
        storage.notes.update(note.id, body="nope")


def test_json_field_round_trips_and_updates(storage: Storage) -> None:
    workflow = storage.workflows.create(name="Review", definition={"steps": [{"id": 1}]})
    assert workflow.definition == {"steps": [{"id": 1}]}
    updated = storage.workflows.update(
        workflow.id, expected_version=1, definition={"steps": [{"id": 1}, {"id": 2}]}
    )
    assert updated.definition["steps"][1] == {"id": 2}
    assert storage.workflows.require(workflow.id).definition["steps"][1] == {"id": 2}


def test_soft_delete_hides_but_keeps_the_row(storage: Storage) -> None:
    task = storage.tasks.create(title="Hide me")
    deleted = storage.tasks.delete(task.id)
    assert deleted.deleted_at is not None
    assert storage.tasks.get(task.id) is None
    assert storage.tasks.get(task.id, include_deleted=True) is not None
    assert storage.tasks.count() == 0
    assert storage.tasks.count(include_deleted=True) == 1


def test_restore_brings_a_record_back(storage: Storage) -> None:
    note = storage.notes.create(title="Back")
    storage.notes.delete(note.id)
    restored = storage.notes.restore(note.id)
    assert restored.deleted_at is None
    assert restored.version == 3
    assert storage.notes.get(note.id) is not None


def test_restore_of_live_record_is_idempotent(storage: Storage) -> None:
    note = storage.notes.create(title="Live")
    assert storage.notes.restore(note.id) == note


def test_delete_and_restore_honour_expected_version(storage: Storage) -> None:
    note = storage.notes.create(title="v")
    storage.notes.update(note.id, expected_version=1, body="x")
    with pytest.raises(ConflictError):
        storage.notes.delete(note.id, expected_version=1)
    assert storage.notes.delete(note.id, expected_version=2).version == 3


def test_all_entity_kinds_round_trip(storage: Storage) -> None:
    project = storage.projects.create(name="p")
    event = storage.events.create(title="Flight", starts_at="2026-12-20T22:00:00.000Z")
    conversation = storage.conversations.create(title="c")
    message = storage.messages.create(conversation_id=conversation.id, role="user", content="hello")
    memory = storage.memories.create(kind="fact", content="likes tea")
    assert event.project_id is None
    assert message.conversation_id == conversation.id
    assert memory.subject == ""
    assert storage.repository("project").require(project.id).name == "p"
    with pytest.raises(ValueError, match="unknown entity type"):
        storage.repository("unicorn")
