"""How records are linked, and what a delete does to the other side of a link."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import StorageError
from desktop_assistant.storage import Storage


def test_deleting_a_conversation_hides_its_messages(storage: Storage) -> None:
    conversation = storage.conversations.create(title="Chat")
    first = storage.messages.create(conversation_id=conversation.id, role="user", content="one")
    second = storage.messages.create(
        conversation_id=conversation.id, role="assistant", content="two"
    )
    storage.conversations.delete(conversation.id)
    assert storage.messages.get(first.id) is None
    assert storage.messages.get(second.id) is None
    assert storage.messages.get(first.id, include_deleted=True) is not None


def test_restoring_a_conversation_restores_the_same_messages(storage: Storage) -> None:
    conversation = storage.conversations.create(title="Chat")
    message = storage.messages.create(conversation_id=conversation.id, role="user", content="keep")
    storage.conversations.delete(conversation.id)
    storage.conversations.restore(conversation.id)
    assert storage.messages.get(message.id) is not None


def test_a_message_deleted_separately_stays_deleted_after_restore(storage: Storage) -> None:
    conversation = storage.conversations.create(title="Chat")
    kept = storage.messages.create(conversation_id=conversation.id, role="user", content="kept")
    removed = storage.messages.create(
        conversation_id=conversation.id, role="assistant", content="removed earlier"
    )
    storage.messages.delete(removed.id)
    storage.conversations.delete(conversation.id)
    storage.conversations.restore(conversation.id)
    assert storage.messages.get(kept.id) is not None
    assert storage.messages.get(removed.id) is None


def test_deleting_a_project_keeps_its_records_and_their_links(storage: Storage) -> None:
    project = storage.projects.create(name="Old project")
    task = storage.tasks.create(title="Survivor", project_id=project.id)
    note = storage.notes.create(title="Also survives", project_id=project.id)
    storage.projects.delete(project.id)
    assert storage.tasks.require(task.id).project_id == project.id
    assert storage.notes.require(note.id).project_id == project.id


def test_purging_a_project_unlinks_but_does_not_delete(storage: Storage) -> None:
    project = storage.projects.create(name="Purge me")
    task = storage.tasks.create(title="Kept", project_id=project.id)
    storage.projects.delete(project.id)
    storage.db.connection().execute("DELETE FROM projects WHERE id = ?", (project.id,))
    assert storage.tasks.require(task.id).project_id is None


def test_purging_a_conversation_cascades_to_messages(storage: Storage) -> None:
    conversation = storage.conversations.create(title="Gone")
    message = storage.messages.create(conversation_id=conversation.id, role="user", content="bye")
    storage.db.connection().execute("DELETE FROM conversations WHERE id = ?", (conversation.id,))
    assert storage.messages.get(message.id, include_deleted=True) is None


def test_messages_of_another_conversation_are_untouched(storage: Storage) -> None:
    doomed = storage.conversations.create(title="Doomed")
    kept = storage.conversations.create(title="Kept")
    doomed_message = storage.messages.create(
        conversation_id=doomed.id, role="user", content="doomed"
    )
    kept_message = storage.messages.create(conversation_id=kept.id, role="user", content="kept")
    storage.conversations.delete(doomed.id)
    assert storage.messages.get(doomed_message.id) is None
    assert storage.messages.get(kept_message.id) is not None


def test_orphan_message_cannot_be_created(storage: Storage) -> None:
    with pytest.raises(StorageError, match="does not exist"):
        storage.messages.create(conversation_id="conv_missing", role="user", content="x")
