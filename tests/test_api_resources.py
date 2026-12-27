"""Resource endpoints over the in-process application: tasks, notes, calendar, files."""

from __future__ import annotations

import time
from dataclasses import replace

from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.services import Services
from support.api import api_call, as_json
from support.mocks import MockServer


def test_task_lifecycle_with_etags(app: Application) -> None:
    created = api_call(app, "POST", "/api/v1/tasks", body={"title": "Book a van"})
    assert created.status == 201
    task = as_json(created)
    assert created.headers["Location"] == f"/api/v1/tasks/{task['id']}"
    assert created.headers["ETag"] == '"1"'

    fetched = api_call(app, "GET", f"/api/v1/tasks/{task['id']}")
    assert fetched.status == 200
    assert fetched.headers["ETag"] == '"1"'

    cached = api_call(app, "GET", f"/api/v1/tasks/{task['id']}", headers={"if-none-match": '"1"'})
    assert cached.status == 304
    assert cached.body == b""

    patched = api_call(
        app,
        "PATCH",
        f"/api/v1/tasks/{task['id']}",
        body={"status": "done"},
        headers={"if-match": '"1"'},
    )
    assert patched.status == 200
    updated = as_json(patched)
    assert updated["status"] == "done"
    assert updated["completed_at"] is not None
    assert updated["version"] == 2


def test_stale_update_is_a_conflict(app: Application) -> None:
    task = as_json(api_call(app, "POST", "/api/v1/tasks", body={"title": "Race"}))
    api_call(
        app,
        "PATCH",
        f"/api/v1/tasks/{task['id']}",
        body={"title": "first"},
        headers={"if-match": '"1"'},
    )
    stale = api_call(
        app,
        "PATCH",
        f"/api/v1/tasks/{task['id']}",
        body={"title": "second"},
        headers={"if-match": '"1"'},
    )
    assert stale.status == 409
    error = as_json(stale)["error"]
    assert error["code"] == "version_conflict"
    assert error["details"] == {"expected_version": 1, "current_version": 2}


def test_task_validation_errors_are_explicit(app: Application) -> None:
    missing = api_call(app, "POST", "/api/v1/tasks", body={})
    assert missing.status == 400
    assert as_json(missing)["error"]["details"]["field"] == "title"

    wrong_type = api_call(app, "POST", "/api/v1/tasks", body={"title": 5})
    assert wrong_type.status == 400

    unknown = api_call(app, "POST", "/api/v1/tasks", body={"title": "x", "colour": "red"})
    assert unknown.status == 400
    assert as_json(unknown)["error"]["details"]["fields"] == ["colour"]

    bad_status = api_call(app, "PATCH", "/api/v1/tasks/tsk_missing", body={"status": "finished"})
    assert bad_status.status == 400


def test_unsupported_media_type(app: Application) -> None:
    response = api_call(
        app,
        "POST",
        "/api/v1/tasks",
        raw=b"title=x",
        headers={"content-type": "text/plain"},
    )
    assert response.status == 415


def test_missing_task_is_404(app: Application) -> None:
    assert api_call(app, "GET", "/api/v1/tasks/tsk_missing").status == 404


def test_delete_restore_and_history(app: Application) -> None:
    task = as_json(api_call(app, "POST", "/api/v1/tasks", body={"title": "Temp"}))
    assert api_call(app, "DELETE", f"/api/v1/tasks/{task['id']}").status == 204
    assert api_call(app, "GET", f"/api/v1/tasks/{task['id']}").status == 404
    restored = api_call(app, "POST", f"/api/v1/tasks/{task['id']}/restore")
    assert restored.status == 200
    history = as_json(api_call(app, "GET", f"/api/v1/tasks/{task['id']}/history"))
    assert [item["change_kind"] for item in history["items"]] == [
        "create",
        "delete",
        "restore",
    ]


def test_complete_and_reopen(app: Application) -> None:
    task = as_json(api_call(app, "POST", "/api/v1/tasks", body={"title": "Finish"}))
    done = as_json(api_call(app, "POST", f"/api/v1/tasks/{task['id']}/complete"))
    assert done["status"] == "done"
    reopened = as_json(api_call(app, "POST", f"/api/v1/tasks/{task['id']}/reopen"))
    assert reopened["status"] == "open"
    assert reopened["completed_at"] is None


def test_note_body_keeps_whitespace(app: Application) -> None:
    note = as_json(api_call(app, "POST", "/api/v1/notes", body={"title": "t", "body": "a\nb\n"}))
    assert note["body"] == "a\nb\n"


def test_notes_can_be_pinned_and_trashed(app: Application) -> None:
    first = as_json(api_call(app, "POST", "/api/v1/notes", body={"title": "Plain"}))
    second = as_json(api_call(app, "POST", "/api/v1/notes", body={"title": "Pinned"}))
    assert second["pinned"] is False

    pinned = as_json(
        api_call(app, "PATCH", f"/api/v1/notes/{second['id']}", body={"pinned": True})
    )
    assert pinned["pinned"] is True

    only_pinned = as_json(api_call(app, "GET", "/api/v1/notes?pinned=true"))
    assert [item["title"] for item in only_pinned["items"]] == ["Pinned"]
    assert only_pinned["count"] == 1

    api_call(app, "DELETE", f"/api/v1/notes/{first['id']}")
    live = as_json(api_call(app, "GET", "/api/v1/notes"))
    assert [item["title"] for item in live["items"]] == ["Pinned"]
    trashed = as_json(api_call(app, "GET", "/api/v1/notes?trashed=true"))
    assert [item["title"] for item in trashed["items"]] == ["Plain"]

    api_call(app, "POST", f"/api/v1/notes/{first['id']}/restore")
    assert as_json(api_call(app, "GET", "/api/v1/notes?trashed=true"))["items"] == []


def test_note_merge_and_conflict(app: Application) -> None:
    note = as_json(api_call(app, "POST", "/api/v1/notes", body={"body": "one\ntwo\n"}))
    api_call(
        app,
        "PATCH",
        f"/api/v1/notes/{note['id']}",
        body={"body": "ONE\ntwo\n"},
        headers={"if-match": '"1"'},
    )
    merged = api_call(
        app,
        "PATCH",
        f"/api/v1/notes/{note['id']}",
        body={"body": "one\ntwo\nTHREE\n", "base_version": 1},
    )
    assert merged.status == 200
    assert as_json(merged)["body"] == "ONE\ntwo\nTHREE\n"

    conflict = api_call(
        app,
        "PATCH",
        f"/api/v1/notes/{note['id']}",
        body={"body": "ONE-CHANGED\ntwo\n", "base_version": 1},
    )
    assert conflict.status == 409
    error = as_json(conflict)["error"]
    assert error["code"] == "merge_conflict"
    assert "<<<<<<< ours" in error["details"]["merged_text"]


def test_calendar_series_exceptions_and_clashes(app: Application) -> None:
    series = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/calendar",
            body={
                "title": "Stand-up",
                "starts_at": "2026-03-22T09:00:00Z",
                "ends_at": "2026-03-22T09:15:00Z",
                "recurrence": {"freq": "weekly", "timezone": "Europe/London"},
            },
        )
    )
    window = as_json(
        api_call(
            app,
            "GET",
            "/api/v1/calendar?start=2026-03-20T00:00:00Z&end=2026-04-01T00:00:00Z&tz=Europe/London",
        )
    )
    assert [item["start"] for item in window["items"]] == [
        "2026-03-22T09:00:00.000Z",
        "2026-03-29T08:00:00.000Z",
    ]
    assert window["conflicts"] == []

    cancelled = api_call(
        app,
        "POST",
        f"/api/v1/calendar/{series['id']}/exceptions",
        body={"original_start": "2026-03-29T08:00:00Z", "cancelled": True},
    )
    assert cancelled.status == 201
    after = as_json(
        api_call(
            app,
            "GET",
            "/api/v1/calendar?start=2026-03-20T00:00:00Z&end=2026-04-01T00:00:00Z",
        )
    )
    assert [item["start"] for item in after["items"]] == ["2026-03-22T09:00:00.000Z"]


def test_calendar_conflicts_are_reported(app: Application) -> None:
    for title, start, end in (
        ("A", "2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z"),
        ("B", "2026-12-15T10:30:00Z", "2026-12-15T11:30:00Z"),
    ):
        api_call(
            app,
            "POST",
            "/api/v1/calendar",
            body={"title": title, "starts_at": start, "ends_at": end},
        )
    window = as_json(
        api_call(app, "GET", "/api/v1/calendar?start=2026-12-15T00:00:00Z&end=2026-12-16T00:00:00Z")
    )
    assert len(window["conflicts"]) == 1


def test_file_endpoints_stay_inside_the_workspace(app: Application) -> None:
    workspaces = as_json(api_call(app, "GET", "/api/v1/workspaces"))
    assert workspaces["items"][0]["name"] == "work"

    written = api_call(
        app,
        "PUT",
        "/api/v1/files/content?workspace=work&path=notes/day.txt",
        raw=b"hello",
    )
    assert written.status == 201

    read = api_call(app, "GET", "/api/v1/files/content?workspace=work&path=notes/day.txt")
    assert read.status == 200
    assert read.body == b"hello"
    assert read.headers["Content-Type"].startswith("text/plain")

    listing = as_json(api_call(app, "GET", "/api/v1/files?workspace=work&path=notes"))
    assert [entry["name"] for entry in listing["items"]] == ["day.txt"]

    escaped = api_call(app, "GET", "/api/v1/files/content?workspace=work&path=../outside.txt")
    assert escaped.status == 403
    assert as_json(escaped)["error"]["code"] == "path_not_allowed"

    assert (
        api_call(app, "DELETE", "/api/v1/files/content?workspace=work&path=notes/day.txt").status
        == 204
    )
    assert (
        api_call(app, "GET", "/api/v1/files/content?workspace=work&path=notes/day.txt").status
        == 404
    )


def test_unknown_workspace_is_404(app: Application) -> None:
    response = api_call(app, "GET", "/api/v1/files?workspace=personal")
    assert response.status == 404


def test_hooks_deliver_task_completion(api_settings, data_dir, mock_server: MockServer) -> None:
    settings = replace(api_settings, hook_urls=[mock_server.url])
    with Services.open(data_dir, settings) as services:
        app = Application(services, settings, build_router(services, settings))
        task = as_json(api_call(app, "POST", "/api/v1/tasks", body={"title": "Notify"}))
        api_call(app, "POST", f"/api/v1/tasks/{task['id']}/complete")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not mock_server.requests:
            time.sleep(0.02)
        assert mock_server.requests
        # The mock server sees the request before the delivery record is written,
        # so wait for the record instead of assuming it is already there.
        completed: list[dict] = []
        wait_until = time.monotonic() + 3
        while True:
            listed = as_json(api_call(app, "GET", "/api/v1/hooks"))
            completed = [item for item in listed["deliveries"] if item["event"] == "task.completed"]
            if (completed and completed[-1]["delivered"] is True) or time.monotonic() > wait_until:
                break
            time.sleep(0.02)
        assert listed["urls"] == [mock_server.url]
        assert completed and completed[-1]["delivered"] is True
