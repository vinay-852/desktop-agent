"""Application rules for tasks and notes, and the change bus."""

from __future__ import annotations

import time

import pytest

from desktop_assistant.errors import MergeConflictError, NotFoundError, ValidationError
from desktop_assistant.services import Services
from desktop_assistant.services.hooks import EventBus
from support.mocks import MockServer


def test_complete_sets_completion_time_and_publishes(services: Services) -> None:
    seen: list[str] = []
    services.bus.subscribe(lambda name, payload: seen.append(name))
    task = services.tasks.create(title="Book a van")
    assert task.completed_at is None
    done = services.tasks.complete(task.id)
    assert done.status == "done"
    assert done.completed_at is not None
    assert "task.completed" in seen


def test_reopen_clears_completion_time(services: Services) -> None:
    task = services.tasks.create(title="Book a van")
    services.tasks.complete(task.id)
    reopened = services.tasks.reopen(task.id)
    assert reopened.status == "open"
    assert reopened.completed_at is None


def test_task_validation_rejects_bad_values(services: Services) -> None:
    with pytest.raises(ValidationError):
        services.tasks.create(title="")
    with pytest.raises(ValidationError):
        services.tasks.create(title="x", priority=9)
    with pytest.raises(ValidationError):
        services.tasks.create(title="x", due_at="tomorrow")
    task = services.tasks.create(title="x")
    with pytest.raises(ValidationError):
        services.tasks.update(task.id, status="finished")
    with pytest.raises(ValidationError):
        services.tasks.update(task.id, colour="red")


def test_task_due_date_is_normalised_to_utc(services: Services) -> None:
    task = services.tasks.create(title="x", due_at="2026-12-20T22:00:00+01:00")
    assert task.due_at == "2026-12-20T21:00:00.000Z"


def test_task_delete_and_restore_publish(services: Services) -> None:
    seen: list[str] = []
    services.bus.subscribe(lambda name, payload: seen.append(name))
    task = services.tasks.create(title="x")
    services.tasks.delete(task.id)
    with pytest.raises(NotFoundError):
        services.tasks.get(task.id)
    services.tasks.restore(task.id)
    assert services.tasks.get(task.id).id == task.id
    assert seen[-2:] == ["task.deleted", "task.restored"]


def test_note_merge_combines_different_lines(services: Services) -> None:
    note = services.notes.create(body="alpha\nbeta\ngamma\n")
    services.notes.update(note.id, expected_version=1, body="ALPHA\nbeta\ngamma\n")
    merged = services.notes.update_merged(note.id, base_version=1, body="alpha\nbeta\nGAMMA\n")
    assert merged.body == "ALPHA\nbeta\nGAMMA\n"


def test_note_merge_conflict_is_reported(services: Services) -> None:
    note = services.notes.create(body="alpha\nbeta\n")
    services.notes.update(note.id, expected_version=1, body="alpha\nBETA-1\n")
    with pytest.raises(MergeConflictError):
        services.notes.update_merged(note.id, base_version=1, body="alpha\nBETA-2\n")


def test_note_limits(services: Services) -> None:
    with pytest.raises(ValidationError):
        services.notes.create(title="x" * 501)
    with pytest.raises(ValidationError):
        services.notes.create(body="x" * 1_000_001)


def test_missing_task_is_not_found(services: Services) -> None:
    with pytest.raises(NotFoundError):
        services.tasks.get("tsk_missing")


def test_hook_delivery_reaches_a_local_endpoint(mock_server: MockServer) -> None:
    bus = EventBus([mock_server.url])
    try:
        bus.publish("task.completed", {"task": {"id": "tsk_1"}})
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not bus.deliveries():
            time.sleep(0.02)
        deliveries = bus.deliveries()
        assert deliveries and deliveries[0]["delivered"] is True
        assert deliveries[0]["event"] == "task.completed"
        assert mock_server.requests and mock_server.requests[0]["path"] == "/"
    finally:
        bus.close()


def test_hook_failure_is_recorded_not_raised() -> None:
    bus = EventBus(["http://127.0.0.1:1"], attempts=1, timeout_s=0.2)
    try:
        bus.publish("task.updated", {"task": {"id": "tsk_1"}})
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not bus.deliveries():
            time.sleep(0.02)
        deliveries = bus.deliveries()
        assert deliveries and deliveries[0]["delivered"] is False
        assert deliveries[0]["error"]
    finally:
        bus.close()
