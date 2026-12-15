"""Route handlers. Each one is thin: parse, call a service, shape the response."""

from __future__ import annotations

import json
import mimetypes
from datetime import UTC, datetime
from typing import Any

from desktop_assistant import __version__
from desktop_assistant.api.app import Application, Request, Response, Router, StreamResponse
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
    job_json,
    job_run_json,
    json_body,
    note_json,
    occurrence_json,
    reject_unknown,
    required_query,
    schedule_json,
    task_json,
    upload_json,
)
from desktop_assistant.api.versions import CURRENT, VERSIONS
from desktop_assistant.config import Settings
from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.jobs.handlers import compose_briefing
from desktop_assistant.jobs.queue import TERMINAL_STATUSES
from desktop_assistant.jobs.streams import keepalive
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

    router.add("GET", "/api/v1/jobs", _list_jobs)
    router.add("GET", "/api/v1/jobs/{job_id}", _get_job)
    router.add("POST", "/api/v1/jobs/{job_id}/cancel", _cancel_job)
    router.add("POST", "/api/v1/jobs/{job_id}/retry", _retry_job)
    router.add("GET", "/api/v1/jobs/{job_id}/events", _job_events)
    router.add("POST", "/api/v1/streams", _start_stream)
    router.add("GET", "/api/v1/events", _global_events)
    router.add("GET", "/api/v1/queue", _queue_state)
    router.add("POST", "/api/v1/queue/pause", _pause_queue)
    router.add("POST", "/api/v1/queue/resume", _resume_queue)

    router.add("POST", "/api/v1/uploads", _start_upload)
    router.add("GET", "/api/v1/uploads/{upload_id}", _get_upload)
    router.add("PUT", "/api/v1/uploads/{upload_id}", _append_upload)
    router.add("POST", "/api/v1/uploads/{upload_id}/complete", _complete_upload)
    router.add("DELETE", "/api/v1/uploads/{upload_id}", _cancel_upload)

    router.add("GET", "/api/v1/schedules", _list_schedules)
    router.add("POST", "/api/v1/schedules", _create_schedule)
    router.add("DELETE", "/api/v1/schedules/{schedule_id}", _delete_schedule)
    router.add("POST", "/api/v1/schedules/{schedule_id}/run", _run_schedule)
    router.add("GET", "/api/v1/briefing", _briefing)
    router.add("GET", "/api/v1/cache", _cache_stats)
    router.add("DELETE", "/api/v1/cache", _cache_invalidate)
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


def _runtime(app: Application) -> Any:
    """Return the background runtime, or explain that this process has none."""
    if app.runtime is None:
        raise ApiError(
            503,
            "not_configured",
            "background work is not running in this process",
        )
    return app.runtime


def _last_event_id(request: Request) -> int | None:
    raw = request.header("last-event-id").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _list_jobs(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    jobs = runtime.queue.list(
        status=request.query_one("status"),
        kind=request.query_one("kind"),
        limit=int_query(request, "limit", 50, 1, 200),
    )
    return Response.json(collection(jobs, job_json))


def _get_job(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    job = runtime.queue.get(params["job_id"])
    if job is None:
        raise NotFoundError("job", params["job_id"])
    return Response.json(
        {
            "job": job_json(job),
            "runs": [job_run_json(run) for run in runtime.queue.runs(job.id)],
        }
    )


def _cancel_job(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    job = runtime.queue.get(params["job_id"])
    if job is None:
        raise NotFoundError("job", params["job_id"])
    return Response.json(job_json(runtime.queue.cancel(job.id)))


def _retry_job(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    job = runtime.queue.get(params["job_id"])
    if job is None:
        raise NotFoundError("job", params["job_id"])
    try:
        requeued = runtime.queue.retry(job.id)
    except ValueError as exc:
        raise ApiError(409, "not_retryable", str(exc)) from exc
    return Response.json(job_json(requeued))


def _start_stream(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"text", "chunks", "delay_s"})
    chunks = body.get("chunks", 12)
    delay = body.get("delay_s", 0.05)
    text = body.get("text", "The assistant is working through this request.")
    if not isinstance(chunks, int) or isinstance(chunks, bool) or not 1 <= chunks <= 1000:
        raise ApiError(400, "invalid_request", "chunks must be 1-1000", details={"field": "chunks"})
    if not isinstance(delay, (int, float)) or isinstance(delay, bool) or not 0 <= delay <= 5:
        raise ApiError(400, "invalid_request", "delay_s must be 0-5", details={"field": "delay_s"})
    if not isinstance(text, str) or len(text) > 10_000:
        raise ApiError(400, "invalid_request", "text must be a string under 10000 characters")
    job = runtime.queue.enqueue(
        "demo.stream",
        {
            "text": text,
            "chunks": chunks,
            "delay_s": float(delay),
            "cancel_on_disconnect": True,
        },
        priority=10,
    )
    return Response.json({"job_id": job.id, "events_url": f"/api/v1/jobs/{job.id}/events"}, 202)


def _final_status(runtime: Any, job_id: str) -> bytes:
    job = runtime.queue.require(job_id)
    payload = json.dumps(
        {"job_id": job.id, "status": job.status, "progress": job.progress},
        separators=(",", ":"),
    )
    return f"event: job.status\ndata: {payload}\n\n".encode()


def _job_events(request: Request, params: dict[str, str], app: Application) -> StreamResponse:
    runtime = _runtime(app)
    job = runtime.queue.get(params["job_id"])
    if job is None:
        raise NotFoundError("job", params["job_id"])
    subscription = runtime.hub.subscribe({f"job:{job.id}"}, _last_event_id(request))
    terminal = job.status in TERMINAL_STATUSES
    cancel_on_close = bool(job.payload.get("cancel_on_disconnect")) and not terminal
    keepalive_s = app.settings.stream_keepalive_s

    def events() -> Any:
        try:
            if terminal:
                while (event := subscription.get(0.01)) is not None:
                    yield event.to_sse()
                yield _final_status(runtime, job.id)
                return
            while True:
                event = subscription.get(keepalive_s)
                if event is None:
                    current = runtime.queue.get(job.id)
                    if current is None or current.status in TERMINAL_STATUSES:
                        while (pending := subscription.get(0.01)) is not None:
                            yield pending.to_sse()
                        yield _final_status(runtime, job.id)
                        return
                    yield keepalive()
                    continue
                yield event.to_sse()
                if event.event in ("job.succeeded", "job.dead", "job.cancelled"):
                    while (pending := subscription.get(0.01)) is not None:
                        yield pending.to_sse()
                    yield _final_status(runtime, job.id)
                    return
        finally:
            runtime.hub.unsubscribe(subscription)
            if cancel_on_close:
                runtime.queue.cancel(job.id)

    return StreamResponse(
        200,
        {
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-store",
        },
        events(),
    )


def _global_events(request: Request, params: dict[str, str], app: Application) -> StreamResponse:
    runtime = _runtime(app)
    subscription = runtime.hub.subscribe(None, _last_event_id(request))
    keepalive_s = app.settings.stream_keepalive_s

    def events() -> Any:
        try:
            while True:
                event = subscription.get(keepalive_s)
                yield event.to_sse() if event is not None else keepalive()
        finally:
            runtime.hub.unsubscribe(subscription)

    return StreamResponse(
        200,
        {
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-store",
        },
        events(),
    )


def _queue_state(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(
        {
            **runtime.queue.stats(),
            "paused": runtime.runner.paused,
            "paused_kinds": sorted(runtime.runner.paused_kinds),
            "workers": app.settings.workers,
        }
    )


def _pause_queue(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"kind"})
    runtime.runner.pause(body.get("kind"))
    return _queue_state(request, params, app)


def _resume_queue(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"kind"})
    runtime.runner.resume(body.get("kind"))
    return _queue_state(request, params, app)


def _start_upload(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"workspace", "path", "size", "sha256", "content_type"})
    for required in ("workspace", "path", "size"):
        if required not in body:
            raise ApiError(
                400, "invalid_request", f"{required} is required", details={"field": required}
            )
    upload = runtime.uploads.start(
        str(body["workspace"]),
        str(body["path"]),
        body["size"],
        sha256=body.get("sha256"),
        content_type=str(body.get("content_type", "")),
    )
    return Response.json(upload_json(upload), 201, {"Location": f"/api/v1/uploads/{upload.id}"})


def _get_upload(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(upload_json(runtime.uploads.require(params["upload_id"])))


def _append_upload(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    offset = int_query(request, "offset", 0, 0, 10**12)
    upload = runtime.uploads.append(params["upload_id"], offset, request.body)
    return Response.json(upload_json(upload))


def _complete_upload(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    upload, job = runtime.uploads.complete(params["upload_id"])
    return Response.json({"upload": upload_json(upload), "job": job_json(job)}, 201)


def _cancel_upload(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    runtime.uploads.cancel(params["upload_id"])
    return Response.empty(204)


def _list_schedules(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    schedules = runtime.scheduler.list(
        enabled=None
        if request.query_one("enabled") is None
        else request.query_one("enabled") not in ("false", "0"),
        limit=int_query(request, "limit", 50, 1, 200),
    )
    return Response.json(collection(schedules, schedule_json))


def _create_schedule(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"kind", "payload", "at", "rule", "timezone", "priority", "catch_up"})
    payload = body.get("payload") or {}
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_request", "payload must be an object")
    priority = body.get("priority", 0)
    if not isinstance(priority, int) or isinstance(priority, bool):
        raise ApiError(400, "invalid_request", "priority must be an integer")
    schedule = runtime.scheduler.create(
        kind=body.get("kind"),
        payload=payload,
        at=body.get("at"),
        rule=body.get("rule"),
        timezone=body.get("timezone", "UTC"),
        priority=priority,
        catch_up=body.get("catch_up", "run_late"),
    )
    return Response.json(schedule_json(schedule), 201)


def _delete_schedule(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    runtime.scheduler.delete(params["schedule_id"])
    return Response.empty(204)


def _run_schedule(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    job = runtime.scheduler.run_now(params["schedule_id"])
    return Response.json(job_json(job), 202)


def _briefing(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    timezone = request.query_one("tz", "UTC") or "UTC"
    today = datetime.now(UTC).date().isoformat()
    key = f"briefing:{today}:{timezone}"

    def compute() -> dict[str, Any]:
        try:
            return compose_briefing(runtime.services, timezone)
        except ValidationError as exc:
            raise ApiError(400, "invalid_request", str(exc), details={"field": exc.field}) from exc

    return Response.json(runtime.cache.get_or_set(key, compute, namespace="briefing"))


def _cache_stats(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.cache.stats())


def _cache_invalidate(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    namespace = request.query_one("namespace")
    key = request.query_one("key")
    if namespace is None and key is None:
        raise ApiError(
            400, "invalid_request", "pass namespace or key", details={"field": "namespace"}
        )
    return Response.json({"removed": runtime.cache.invalidate(namespace=namespace, key=key)})
