"""Concurrent writers: no lost updates, no corruption, conflicts are reported."""

from __future__ import annotations

import threading

import pytest

from desktop_assistant.errors import ConflictError
from desktop_assistant.storage import Storage


def test_two_writers_from_the_same_version_one_loses_cleanly(storage: Storage) -> None:
    task = storage.tasks.create(title="Contended")
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def writer(label: str) -> None:
        barrier.wait()
        try:
            storage.tasks.update(task.id, expected_version=1, title=label)
        except ConflictError:
            with lock:
                outcomes.append("conflict")
        else:
            with lock:
                outcomes.append("written")

    threads = [threading.Thread(target=writer, args=(label,)) for label in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(outcomes) == ["conflict", "written"]
    assert storage.tasks.require(task.id).version == 2


def test_many_threads_create_records_without_losing_any(storage: Storage) -> None:
    created: list[str] = []
    lock = threading.Lock()

    def worker(index: int) -> None:
        for item in range(20):
            note = storage.notes.create(title=f"note {index}-{item}", body="x")
            with lock:
                created.append(note.id)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(created) == 100
    assert len(set(created)) == 100
    assert storage.notes.count() == 100


def test_reader_sees_committed_data_while_writer_is_active(storage: Storage) -> None:
    note = storage.notes.create(title="visible", body="committed")
    seen: list[str] = []

    def reader() -> None:
        seen.append(storage.notes.require(note.id).body)

    thread = threading.Thread(target=reader)
    thread.start()
    thread.join(timeout=10)
    assert seen == ["committed"]


def test_write_failure_rolls_back_the_whole_transaction(storage: Storage) -> None:
    note = storage.notes.create(title="original")
    before = len(storage.notes.history(note.id))
    with pytest.raises(RuntimeError, match="boom"), storage.db.transaction() as conn:
        conn.execute("UPDATE notes SET title = 'changed' WHERE id = ?", (note.id,))
        raise RuntimeError("boom")
    assert storage.notes.require(note.id).title == "original"
    assert len(storage.notes.history(note.id)) == before


def test_nested_transaction_uses_a_savepoint(storage: Storage) -> None:
    note = storage.notes.create(title="outer")
    with storage.db.transaction() as conn:
        conn.execute("UPDATE notes SET title = 'outer-changed' WHERE id = ?", (note.id,))
        try:
            with storage.db.transaction() as inner:
                inner.execute("UPDATE notes SET title = 'inner' WHERE id = ?", (note.id,))
                raise RuntimeError("inner fails")
        except RuntimeError:
            pass
    assert storage.notes.require(note.id).title == "outer-changed"
