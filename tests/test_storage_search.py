"""Full-text search over notes, tasks and messages."""

from __future__ import annotations

from desktop_assistant.storage import Storage
from desktop_assistant.storage.search import build_match


def test_search_finds_notes_by_body(storage: Storage) -> None:
    storage.notes.create(title="Travel", body="the flight lands after midnight")
    hits = storage.search("midnight")
    assert [(hit.kind, hit.title) for hit in hits] == [("note", "Travel")]
    assert "[midnight]" in hits[0].snippet


def test_search_covers_all_three_kinds(storage: Storage) -> None:
    storage.notes.create(title="Van hire", body="confirm the van")
    storage.tasks.create(title="Book the van")
    conversation = storage.conversations.create(title="Move")
    storage.messages.create(
        conversation_id=conversation.id, role="user", content="the van is booked"
    )
    kinds = {hit.kind for hit in storage.search("van")}
    assert kinds == {"note", "task", "message"}


def test_search_can_be_restricted_to_one_kind(storage: Storage) -> None:
    storage.notes.create(title="shared word")
    storage.tasks.create(title="shared word")
    hits = storage.search("shared", kinds=["task"])
    assert [hit.kind for hit in hits] == ["task"]


def test_search_is_prefix_aware(storage: Storage) -> None:
    storage.notes.create(title="Refinancing", body="bank")
    assert storage.search("refin") != []


def test_search_hides_soft_deleted_records(storage: Storage) -> None:
    note = storage.notes.create(title="Ephemeral", body="unique phrase here")
    assert storage.search("ephemeral") != []
    storage.notes.delete(note.id)
    assert storage.search("ephemeral") == []


def test_search_survives_deleted_conversation(storage: Storage) -> None:
    conversation = storage.conversations.create(title="Chat")
    storage.messages.create(
        conversation_id=conversation.id, role="user", content="secret garden plan"
    )
    storage.conversations.delete(conversation.id)
    assert storage.search("garden") == []


def test_search_ignores_empty_and_punctuation_only_queries(storage: Storage) -> None:
    storage.notes.create(title="Anything")
    assert storage.search("") == []
    assert storage.search("   ") == []
    assert storage.search("!!!") == []
    assert storage.search("anything", limit=0) == []


def test_search_operators_are_treated_as_words(storage: Storage) -> None:
    storage.notes.create(title="plain text")
    assert build_match('NEAR("a" "b") OR *') == '"NEAR"* AND "a"* AND "b"* AND "OR"*'
    assert storage.search('text OR "quoted"') == []


def test_search_returns_hits_ordered_by_rank(storage: Storage) -> None:
    storage.notes.create(title="gardening", body="tomatoes and beans")
    storage.notes.create(title="long text", body=("gardening " * 20) + "filler")
    hits = storage.search("gardening")
    assert len(hits) == 2
    assert [hit.rank for hit in hits] == sorted(hit.rank for hit in hits)


def test_search_respects_limit(storage: Storage) -> None:
    for index in range(5):
        storage.notes.create(title=f"repeated word {index}")
    assert len(storage.search("repeated", limit=2)) == 2


def test_search_index_follows_updates(storage: Storage) -> None:
    note = storage.notes.create(title="alpha", body="one")
    storage.notes.update(note.id, expected_version=1, body="completely different")
    assert storage.search("alpha") != []
    assert storage.search("completely") != []
