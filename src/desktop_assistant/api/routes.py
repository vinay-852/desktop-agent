"""Route handlers. Each one is thin: parse, call a service, shape the response."""

from __future__ import annotations

import mimetypes
from typing import Any

from desktop_assistant import __version__
from desktop_assistant.api.app import Application, Request, Response, Router
from desktop_assistant.api.docs import EXPLORER_HTML
from desktop_assistant.api.errors import ApiError
from desktop_assistant.api.openapi import openapi_document
from desktop_assistant.api.schemas import (
    change_json,
    collection,
    conflict_json,
    event_json,
    expected_version,
    hit_json,
    int_query,
    json_body,
    note_json,
    occurrence_json,
    reject_unknown,
    required_query,
    task_json,
)
from desktop_assistant.api.versions import CURRENT, VERSIONS
from desktop_assistant.config import Settings
from desktop_assistant.services import Services
from desktop_assistant.storage.migrations import LATEST_VERSION

TASK_CREATE_FIELDS = frozenset({"title", "details", "priority", "due_at", "project_id"})
TASK_UPDATE_FIELDS = TASK_CREATE_FIELDS | {"status", "completed_at", "version"}
NOTE_CREATE_FIELDS = frozenset({"title", "body", "project_id"})
NOTE_UPDATE_FIELDS = NOTE_CREATE_FIELDS | {"version", "base_version"}
EVENT_CREATE_FIELDS = frozenset(
    {"title", "starts_at", "ends_at", "location", "details", "project_id", "recurrence"}
)
EVENT_UPDATE_FIELDS = EVENT_CREATE_FIELDS | {"version"}
EXCEPTION_FIELDS = frozenset(
    {"original_start", "cancelled", "starts_at", "ends_at", "title", "location"}
)


def build_router(services: Services, settings: Settings) -> Router:
    """Register every endpoint of the current API version."""
    router = Router()
    router.add("GET", "/", _explorer)
    router.add("GET", "/api/openapi.json", _openapi)
    router.add("GET", "/api/v1/health", _health)

    router.add("GET", "/api/v1/tasks", _list_tasks)
    router.add("POST", "/api/v1/tasks", _create_task)
    router.add("GET", "/api/v1/tasks/{task_id}", _get_task)
    router.add("PATCH", "/api/v1/tasks/{task_id}", _update_task)
    router.add("POST", "/api/v1/tasks/{task_id}/complete", _complete_task)
    router.add("POST", "/api/v1/tasks/{task_id}/reopen", _reopen_task)
    router.add("DELETE", "/api/v1/tasks/{task_id}", _delete_task)
    router.add("POST", "/api/v1/tasks/{task_id}/restore", _restore_task)
    router.add("GET", "/api/v1/tasks/{task_id}/history", _task_history)

    router.add("GET", "/api/v1/notes", _list_notes)
    router.add("POST", "/api/v1/notes", _create_note)
    router.add("GET", "/api/v1/notes/{note_id}", _get_note)
    router.add("PATCH", "/api/v1/notes/{note_id}", _update_note)
    router.add("DELETE", "/api/v1/notes/{note_id}", _delete_note)
    router.add("POST", "/api/v1/notes/{note_id}/restore", _restore_note)
    router.add("GET", "/api/v1/notes/{note_id}/history", _note_history)

    router.add("GET", "/api/v1/calendar", _calendar_window)
    router.add("POST", "/api/v1/calendar", _create_event)
    router.add("GET", "/api/v1/calendar/{event_id}", _get_event)
    router.add("PATCH", "/api/v1/calendar/{event_id}", _update_event)
    router.add("DELETE", "/api/v1/calendar/{event_id}", _delete_event)
    router.add("POST", "/api/v1/calendar/{event_id}/exceptions", _add_exception)

    router.add("GET", "/api/v1/search", _search)
    router.add("GET", "/api/v1/workspaces", _workspaces)
    router.add("GET", "/api/v1/files", _list_files)
    router.add("GET", "/api/v1/files/content", _read_file)
    router.add("PUT", "/api/v1/files/content", _write_file)
    router.add("DELETE", "/api/v1/files/content", _delete_file)
    router.add("GET", "/api/v1/hooks", _hooks)
    return router


def _explorer(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.payload(EXPLORER_HTML.encode("utf-8"), content_type="text/html; charset=utf-8")


def _openapi(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json(openapi_document())


def _health(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json(
        {
            "status": "ok",
            "api_version": CURRENT,
            "app_version": __version__,
            "schema_version": LATEST_VERSION,
            "versions": [{"name": version.name, "status": version.status} for version in VERSIONS],
        }
    )


def _single(request: Request, payload: dict[str, Any], version: int) -> Response:
    tag = f'"{version}"'
    if request.header("if-none-match").strip() == tag:
        return Response.empty(304, {"ETag": tag})
    return Response.json(payload, headers={"ETag": tag})


def _created(payload: dict[str, Any], location: str, version: int) -> Response:
    return Response.json(payload, 201, {"Location": location, "ETag": f'"{version}"'})


def _list_tasks(request: Request, params: dict[str, str], app: Application) -> Response:
    items = app.services.tasks.list(
        status=request.query_one("status"),
        limit=int_query(request, "limit", 50, 1, 200),
        offset=int_query(request, "offset", 0, 0, 1_000_000),
    )
    return Response.json(collection(items, task_json))


def _create_task(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, TASK_CREATE_FIELDS)
    task = app.services.tasks.create(
        title=body.get("title"),
        details=body.get("details", ""),
        priority=body.get("priority", 3),
        due_at=body.get("due_at"),
        project_id=body.get("project_id"),
    )
    return _created(task_json(task), f"/api/v1/tasks/{task.id}", task.version)


def _get_task(request: Request, params: dict[str, str], app: Application) -> Response:
    task = app.services.tasks.get(params["task_id"])
    return _single(request, task_json(task), task.version)


def _update_task(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, TASK_UPDATE_FIELDS)
    version = expected_version(request, body)
    changes = {name: value for name, value in body.items() if name != "version"}
    task = app.services.tasks.update(params["task_id"], expected_version=version, **changes)
    return _single(request, task_json(task), task.version)


def _complete_task(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    version = expected_version(request, body)
    task = app.services.tasks.complete(params["task_id"], expected_version=version)
    return _single(request, task_json(task), task.version)


def _reopen_task(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    version = expected_version(request, body)
    task = app.services.tasks.reopen(params["task_id"], expected_version=version)
    return _single(request, task_json(task), task.version)


def _delete_task(request: Request, params: dict[str, str], app: Application) -> Response:
    app.services.tasks.delete(params["task_id"])
    return Response.empty(204)


def _restore_task(request: Request, params: dict[str, str], app: Application) -> Response:
    task = app.services.tasks.restore(params["task_id"])
    return _single(request, task_json(task), task.version)


def _task_history(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json(collection(app.services.tasks.history(params["task_id"]), change_json))


def _list_notes(request: Request, params: dict[str, str], app: Application) -> Response:
    items = app.services.notes.list(
        limit=int_query(request, "limit", 50, 1, 200),
        offset=int_query(request, "offset", 0, 0, 1_000_000),
    )
    return Response.json(collection(items, note_json))


def _create_note(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, NOTE_CREATE_FIELDS)
    note = app.services.notes.create(
        title=body.get("title", ""),
        body=body.get("body", ""),
        project_id=body.get("project_id"),
    )
    return _created(note_json(note), f"/api/v1/notes/{note.id}", note.version)


def _get_note(request: Request, params: dict[str, str], app: Application) -> Response:
    note = app.services.notes.get(params["note_id"])
    return _single(request, note_json(note), note.version)


def _update_note(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, NOTE_UPDATE_FIELDS)
    version = expected_version(request, body)
    changes = {
        name: value for name, value in body.items() if name not in {"version", "base_version"}
    }
    note_id = params["note_id"]
    if "base_version" in body:
        if "body" not in changes:
            raise ApiError(
                400, "invalid_request", "base_version needs a body", details={"field": "body"}
            )
        note = app.services.notes.update_merged(
            note_id,
            base_version=body["base_version"],
            body=changes.pop("body"),
            expected_version=version,
        )
        if changes:
            note = app.services.notes.update(note_id, expected_version=note.version, **changes)
    else:
        note = app.services.notes.update(note_id, expected_version=version, **changes)
    return _single(request, note_json(note), note.version)


def _delete_note(request: Request, params: dict[str, str], app: Application) -> Response:
    app.services.notes.delete(params["note_id"])
    return Response.empty(204)


def _restore_note(request: Request, params: dict[str, str], app: Application) -> Response:
    note = app.services.notes.restore(params["note_id"])
    return _single(request, note_json(note), note.version)


def _note_history(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json(collection(app.services.notes.history(params["note_id"]), change_json))


def _calendar_window(request: Request, params: dict[str, str], app: Application) -> Response:
    view = app.services.calendar.between(
        start=required_query(request, "start"),
        end=required_query(request, "end"),
        timezone=request.query_one("tz", "UTC") or "UTC",
    )
    return Response.json(
        {
            "items": [occurrence_json(item) for item in view.occurrences],
            "count": len(view.occurrences),
            "conflicts": [conflict_json(item) for item in view.conflicts],
        }
    )


def _create_event(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, EVENT_CREATE_FIELDS)
    event = app.services.calendar.create(
        title=body.get("title"),
        starts_at=body.get("starts_at"),
        ends_at=body.get("ends_at"),
        location=body.get("location", ""),
        details=body.get("details", ""),
        project_id=body.get("project_id"),
        recurrence=body.get("recurrence"),
    )
    return _created(event_json(event), f"/api/v1/calendar/{event.id}", event.version)


def _get_event(request: Request, params: dict[str, str], app: Application) -> Response:
    event = app.services.calendar.get(params["event_id"])
    return _single(request, event_json(event), event.version)


def _update_event(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, EVENT_UPDATE_FIELDS)
    version = expected_version(request, body)
    changes = {name: value for name, value in body.items() if name != "version"}
    event = app.services.calendar.update(params["event_id"], expected_version=version, **changes)
    return _single(request, event_json(event), event.version)


def _delete_event(request: Request, params: dict[str, str], app: Application) -> Response:
    app.services.calendar.delete(params["event_id"])
    return Response.empty(204)


def _add_exception(request: Request, params: dict[str, str], app: Application) -> Response:
    body = json_body(request)
    reject_unknown(body, EXCEPTION_FIELDS)
    if "original_start" not in body:
        raise ApiError(
            400,
            "invalid_request",
            "original_start is required",
            details={"field": "original_start"},
        )
    event = app.services.calendar.add_exception(
        params["event_id"],
        original_start=body.get("original_start"),
        cancelled=bool(body.get("cancelled", False)),
        starts_at=body.get("starts_at"),
        ends_at=body.get("ends_at"),
        title=body.get("title"),
        location=body.get("location"),
    )
    return _created(event_json(event), f"/api/v1/calendar/{event.id}", event.version)


def _search(request: Request, params: dict[str, str], app: Application) -> Response:
    hits = app.services.search(
        required_query(request, "q"),
        kinds=request.query.get("kind") or None,
        limit=int_query(request, "limit", 20, 1, 100),
    )
    return Response.json(collection(hits, hit_json))


def _workspaces(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json({"items": app.services.files.roots()})


def _list_files(request: Request, params: dict[str, str], app: Application) -> Response:
    workspace = required_query(request, "workspace")
    path = request.query_one("path", "") or ""
    entries = app.services.files.list(workspace, path)
    return Response.json({"workspace": workspace, "path": path, "items": entries})


def _read_file(request: Request, params: dict[str, str], app: Application) -> Response:
    workspace = required_query(request, "workspace")
    path = required_query(request, "path")
    data = app.services.files.read(workspace, path)
    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    return Response.payload(data, content_type=content_type)


def _write_file(request: Request, params: dict[str, str], app: Application) -> Response:
    workspace = required_query(request, "workspace")
    path = required_query(request, "path")
    metadata = app.services.files.write(workspace, path, request.body)
    return Response.json(metadata, 201)


def _delete_file(request: Request, params: dict[str, str], app: Application) -> Response:
    workspace = required_query(request, "workspace")
    path = required_query(request, "path")
    app.services.files.delete(workspace, path)
    return Response.empty(204)


def _hooks(request: Request, params: dict[str, str], app: Application) -> Response:
    return Response.json(
        {
            "urls": list(app.settings.hook_urls),
            "deliveries": app.services.bus.deliveries(),
        }
    )
