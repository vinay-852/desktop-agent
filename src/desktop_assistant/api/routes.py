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
    call_json,
    change_json,
    collection,
    conflict_json,
    conversation_json,
    event_json,
    expected_version,
    hit_json,
    int_query,
    job_json,
    job_run_json,
    json_body,
    message_json,
    model_json,
    note_json,
    occurrence_json,
    reject_unknown,
    required_query,
    schedule_json,
    task_json,
    upload_json,
)
from desktop_assistant.api.versions import CURRENT, VERSIONS
from desktop_assistant.assistants import catalogue as assistant_catalogue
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

    router.add("GET", "/api/v1/models", _list_models)
    router.add("POST", "/api/v1/models", _add_model)
    router.add("PATCH", "/api/v1/models/{name}", _update_model)
    router.add("GET", "/api/v1/providers", _list_providers)
    router.add("POST", "/api/v1/default-model", _set_default_model)
    router.add("GET", "/api/v1/costs", _costs)
    router.add("GET", "/api/v1/llm/calls", _llm_calls)
    router.add("GET", "/api/v1/conversations", _list_conversations)
    router.add("POST", "/api/v1/conversations", _create_conversation)
    router.add("GET", "/api/v1/conversations/{conversation_id}", _get_conversation)
    router.add("GET", "/api/v1/conversations/{conversation_id}/messages", _conversation_messages)
    router.add("GET", "/api/v1/assistants", _list_assistants)
    router.add("POST", "/api/v1/assistants/{assistant}/messages", _assistant_message)

    router.add("POST", "/api/v1/index/scan", _index_scan)
    router.add("POST", "/api/v1/index/rebuild", _index_rebuild)
    router.add("POST", "/api/v1/index/repair", _index_repair)
    router.add("GET", "/api/v1/index", _index_status)
    router.add("GET", "/api/v1/documents", _list_documents)
    router.add("GET", "/api/v1/documents/{document_id}", _get_document)
    router.add("POST", "/api/v1/knowledge/search", _knowledge_search)
    router.add("POST", "/api/v1/knowledge/ask", _knowledge_ask)
    router.add("GET", "/api/v1/contradictions", _contradictions)
    router.add(
        "POST",
        "/api/v1/contradictions/{contradiction_id}/dismiss",
        _dismiss_contradiction,
    )
    router.add("GET", "/api/v1/eval/questions", _eval_questions)
    router.add("POST", "/api/v1/eval/questions", _add_eval_question)
    router.add("POST", "/api/v1/eval/run", _eval_run)
    router.add("GET", "/api/v1/eval/runs", _eval_runs)

    router.add("POST", "/api/v1/workflows/{kind}/runs", _start_workflow)
    router.add("GET", "/api/v1/workflows/runs", _list_workflow_runs)
    router.add("GET", "/api/v1/workflows/runs/{run_id}", _get_workflow_run)
    router.add("POST", "/api/v1/workflows/runs/{run_id}/resume", _resume_workflow)
    router.add("POST", "/api/v1/workflows/runs/{run_id}/replay", _replay_workflow)
    router.add("POST", "/api/v1/workflows/runs/{run_id}/branch", _branch_workflow)
    router.add("POST", "/api/v1/workflows/runs/{run_id}/pause", _pause_workflow)
    router.add("GET", "/api/v1/workflows/runs/{run_id}/compare", _compare_workflow)
    router.add("GET", "/api/v1/workflows/runs/{run_id}/events", _workflow_events)
    router.add("GET", "/api/v1/meetings/trends", _meeting_trends)

    router.add("GET", "/api/v1/memories", _list_memories)
    router.add("POST", "/api/v1/memories", _remember)
    router.add("GET", "/api/v1/memories/conflicts", _memory_conflicts)
    router.add("POST", "/api/v1/memories/conflicts/{conflict_id}/resolve", _resolve_memory_conflict)
    router.add("POST", "/api/v1/memories/cleanup", _cleanup_memories)
    router.add("GET", "/api/v1/memories/{memory_id}/explain", _explain_memory)
    router.add("PATCH", "/api/v1/memories/{memory_id}", _update_memory)
    router.add("DELETE", "/api/v1/memories/{memory_id}", _forget_memory)

    router.add("GET", "/api/v1/approvals", _list_approvals)
    router.add("POST", "/api/v1/approvals/{approval_id}/approve", _approve)
    router.add("POST", "/api/v1/approvals/{approval_id}/reject", _reject)
    router.add("GET", "/api/v1/audit", _audit_entries)
    router.add("GET", "/api/v1/audit/verify", _audit_verify)
    router.add("GET", "/api/v1/alerts", _list_alerts)
    router.add("POST", "/api/v1/alerts/{alert_id}/ack", _ack_alert)
    router.add("GET", "/api/v1/data/summary", _data_summary)
    router.add("GET", "/api/v1/data/export", _data_export)
    router.add("POST", "/api/v1/data/delete", _data_delete)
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
    candidates = {
        candidate.strip().strip('"')
        for candidate in request.header("if-none-match").split(",")
        if candidate.strip()
    }
    if str(version) in candidates:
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


def _list_models(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    models = runtime.models.list()
    return Response.json(
        {
            "items": [
                model_json(model, key_configured=runtime.models.key_for(model) is not None)
                for model in models
            ],
            "default": runtime.models.default(),
            "fallbacks": list(app.settings.model_fallbacks),
        }
    )


def _add_model(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(
        body,
        {
            "name",
            "provider",
            "model_id",
            "base_url",
            "input_price",
            "output_price",
            "context_window",
            "strength",
            "enabled",
        },
    )
    model = runtime.models.add(
        name=str(body.get("name", "")),
        provider=str(body.get("provider", "")),
        model_id=str(body.get("model_id", "")),
        base_url=str(body.get("base_url", "")),
        input_price=float(body.get("input_price", 0.0)),
        output_price=float(body.get("output_price", 0.0)),
        context_window=int(body.get("context_window", 0)),
        strength=int(body.get("strength", 3)),
        enabled=bool(body.get("enabled", True)),
    )
    return Response.json(
        model_json(model, key_configured=runtime.models.key_for(model) is not None), 201
    )


def _update_model(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(
        body,
        {
            "provider",
            "model_id",
            "base_url",
            "input_price",
            "output_price",
            "context_window",
            "strength",
            "enabled",
        },
    )
    model = runtime.models.update(params["name"], **body)
    return Response.json(
        model_json(model, key_configured=runtime.models.key_for(model) is not None)
    )


def _list_providers(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json({"items": runtime.models.providers()})


def _set_default_model(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"model", "confirm"})
    name = str(body.get("model", "")).strip()
    if not name:
        raise ApiError(400, "invalid_request", "model is required", details={"field": "model"})
    record = runtime.models.require(name)
    if not record.enabled:
        raise ApiError(409, "model_disabled", f"model {name!r} is disabled")
    if runtime.models.key_for(record) is None:
        raise ApiError(
            409,
            "model_unavailable",
            f"model {name!r} has no API key configured",
        )
    current_name = runtime.models.default()
    current = runtime.models.get(current_name) if current_name else None
    warnings: list[str] = []
    if current is not None and current.name != record.name:
        if record.strength > current.strength:
            warnings.append(
                f"{record.name} is stronger than {current.name} "
                f"({record.strength}/5 vs {current.strength}/5)"
            )
        if (
            record.output_price > current.output_price
            and record.output_price > current.output_price * 1.5
        ):
            warnings.append(
                f"{record.name} is more expensive than {current.name} "
                f"(${record.output_price}/M vs ${current.output_price}/M output)"
            )
    if warnings and not body.get("confirm"):
        raise ApiError(
            409,
            "confirmation_required",
            "confirm the change after reviewing the warnings",
            details={"warnings": warnings, "model": record.name},
        )
    runtime.models.set_default(record.name)
    return Response.json({"model": record.name, "warnings": warnings})


def _costs(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(
        runtime.call_log.totals(since=request.query_one("since"), until=request.query_one("until"))
    )


def _llm_calls(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    calls = runtime.call_log.list(
        limit=int_query(request, "limit", 50, 1, 200),
        model=request.query_one("model"),
        status=request.query_one("status"),
    )
    return Response.json(collection(calls, call_json))


def _list_conversations(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    conversations = runtime.services.conversations.list(
        limit=int_query(request, "limit", 50, 1, 200)
    )
    return Response.json(collection(conversations, conversation_json))


def _create_conversation(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"title"})
    conversation = runtime.services.conversations.create(title=body.get("title", ""))
    return Response.json(conversation_json(conversation), 201)


def _get_conversation(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    conversation = runtime.services.conversations.get(params["conversation_id"])
    messages = runtime.services.conversations.messages(conversation.id)
    return Response.json(
        {
            "conversation": conversation_json(conversation),
            "messages": [message_json(message) for message in messages],
        }
    )


def _conversation_messages(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    messages = runtime.services.conversations.messages(
        params["conversation_id"], limit=int_query(request, "limit", 200, 1, 500)
    )
    return Response.json(collection(messages, message_json))


def _list_assistants(request: Request, params: dict[str, str], app: Application) -> Response:
    _runtime(app)
    return Response.json({"items": assistant_catalogue()})


def _assistant_message(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    assistant = runtime.assistants.get(params["assistant"])
    if assistant is None:
        raise NotFoundError("assistant", params["assistant"])
    body = json_body(request)
    reject_unknown(body, {"message", "conversation_id", "model", "dry_run"})
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ApiError(400, "invalid_request", "message is required", details={"field": "message"})
    reply = assistant.reply(
        message,
        conversation_id=body.get("conversation_id"),
        model=body.get("model"),
        dry_run=bool(body.get("dry_run", False)),
    )
    return Response.json(
        {
            "reply": reply.reply,
            "conversation_id": reply.conversation_id,
            "model": reply.model,
            "usage": {
                "tokens_in": reply.tokens_in,
                "tokens_out": reply.tokens_out,
                "cost_usd": reply.cost_usd,
            },
            "attempts": reply.attempts,
            "tools_used": reply.tools_used,
            "sources": reply.sources,
            "conflicts": reply.conflicts,
            "dry_run": reply.dry_run,
            "warnings": reply.warnings,
        }
    )


def _workspace_arg(runtime: Any, body: dict[str, Any]) -> str:
    workspace = str(body.get("workspace", "")).strip()
    if workspace not in runtime.settings_provider().workspaces:
        raise ApiError(
            400,
            "unknown_workspace",
            f"workspace {workspace!r} is not configured",
            details={"field": "workspace"},
        )
    return workspace


def _index_scan(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"workspace", "path"})
    workspace = _workspace_arg(runtime, body)
    job = runtime.queue.enqueue(
        "index.folder",
        {"workspace": workspace, "path": str(body.get("path", ""))},
        priority=5,
    )
    return Response.json({"job_id": job.id, "status_url": f"/api/v1/jobs/{job.id}"}, 202)


def _index_rebuild(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"workspace"})
    workspace = _workspace_arg(runtime, body)
    job = runtime.queue.enqueue("index.rebuild", {"workspace": workspace}, priority=4)
    return Response.json({"job_id": job.id}, 202)


def _index_repair(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.knowledge.repair())


def _index_status(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.knowledge.status(request.query_one("workspace")))


def _list_documents(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    documents = runtime.knowledge_store.list_documents(
        workspace=request.query_one("workspace"),
        status=request.query_one("status"),
        limit=int_query(request, "limit", 200, 1, 500),
    )
    return Response.json(
        {
            "items": [
                {
                    "id": document.id,
                    "workspace": document.workspace,
                    "path": document.path,
                    "title": document.title,
                    "kind": document.kind,
                    "status": document.status,
                    "chunks": document.chunk_count,
                    "error": document.error,
                    "indexed_at": document.indexed_at,
                }
                for document in documents
            ],
            "count": len(documents),
        }
    )


def _get_document(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    document = runtime.knowledge_store.get_document(params["document_id"])
    if document is None:
        raise NotFoundError("document", params["document_id"])
    return Response.json(
        {
            "id": document.id,
            "workspace": document.workspace,
            "path": document.path,
            "title": document.title,
            "kind": document.kind,
            "status": document.status,
            "chunks": document.chunk_count,
            "error": document.error,
            "indexed_at": document.indexed_at,
        }
    )


def _knowledge_search(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"question", "workspace", "k"})
    question = body.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ApiError(
            400, "invalid_request", "question is required", details={"field": "question"}
        )
    results = runtime.knowledge.search(
        question,
        workspace=body.get("workspace"),
        k=body.get("k"),
    )
    return Response.json({"items": [item.to_dict() for item in results], "count": len(results)})


def _knowledge_ask(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"question", "workspace", "k", "model", "conflicts"})
    question = body.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ApiError(
            400, "invalid_request", "question is required", details={"field": "question"}
        )
    answer = runtime.knowledge.ask(
        question,
        workspace=body.get("workspace"),
        k=body.get("k"),
        model=body.get("model"),
        check_conflicts=bool(body.get("conflicts", False)),
    )
    completion = answer.completion
    return Response.json(
        {
            "reply": answer.text,
            "found": answer.found,
            "sources": answer.sources,
            "conflicts": answer.conflicts,
            "usage": {
                "model": completion.model if completion else "",
                "tokens_in": completion.tokens_in if completion else 0,
                "tokens_out": completion.tokens_out if completion else 0,
                "cost_usd": completion.cost_usd if completion else 0.0,
            },
        }
    )


def _contradictions(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    items = runtime.knowledge.contradictions(request.query_one("status", "open") or "open")
    return Response.json({"items": items, "count": len(items)})


def _dismiss_contradiction(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    try:
        contradiction_id = int(params["contradiction_id"])
    except ValueError as exc:
        raise ApiError(400, "invalid_request", "id must be a number") from exc
    if not runtime.knowledge.dismiss_contradiction(contradiction_id):
        raise NotFoundError("contradiction", params["contradiction_id"])
    return Response.empty(204)


def _eval_questions(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    items = runtime.knowledge.eval_questions()
    return Response.json({"items": items, "count": len(items)})


def _add_eval_question(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"question", "expected_paths"})
    expected = body.get("expected_paths")
    if not isinstance(expected, list) or not all(isinstance(item, str) for item in expected):
        raise ApiError(
            400,
            "invalid_request",
            "expected_paths must be a list of paths",
            details={"field": "expected_paths"},
        )
    question_id = runtime.knowledge.add_eval_question(str(body.get("question", "")), expected)
    return Response.json({"id": question_id}, 201)


def _eval_run(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"k"})
    return Response.json(runtime.knowledge.eval_run(k=body.get("k")))


def _eval_runs(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    runs = runtime.knowledge.eval_runs(limit=int_query(request, "limit", 20, 1, 100))
    return Response.json({"items": runs, "count": len(runs)})


REQUIRED_WORKFLOW_INPUT = {
    "meeting": ("transcript",),
    "presentation": ("topic",),
    "email": ("message",),
}


def _workflow_json(run: Any) -> dict[str, Any]:
    return {
        "id": run.id,
        "kind": run.kind,
        "status": run.status,
        "input": run.input,
        "result": run.result,
        "error": run.error,
        "partial": run.partial,
        "parent_id": run.parent_id,
        "branch_of_step": run.branch_of_step,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
        "finished_at": run.finished_at,
    }


def _start_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    kind = params["kind"]
    body = json_body(request)
    for required in REQUIRED_WORKFLOW_INPUT.get(kind, ()):
        if not str(body.get(required, "")).strip():
            raise ApiError(
                400,
                "invalid_request",
                f"{required} is required",
                details={"field": required},
            )
    try:
        run = runtime.workflows.submit(kind, body)
    except ValueError as exc:
        raise ApiError(400, "unknown_workflow", str(exc)) from exc
    return Response.json(
        {"run_id": run.id, "events_url": f"/api/v1/workflows/runs/{run.id}/events"}, 202
    )


def _list_workflow_runs(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    runs = runtime.workflow_store.list(
        kind=request.query_one("kind"),
        status=request.query_one("status"),
        limit=int_query(request, "limit", 50, 1, 200),
    )
    return Response.json({"items": [_workflow_json(run) for run in runs], "count": len(runs)})


def _get_workflow_run(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    run = runtime.workflows.require(params["run_id"])
    return Response.json(
        {"run": _workflow_json(run), "steps": runtime.workflow_store.steps(run.id)}
    )


def _resume_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    try:
        run = runtime.workflows.resume(params["run_id"])
    except ValueError as exc:
        raise ApiError(409, "not_resumable", str(exc)) from exc
    return Response.json(_workflow_json(run), 202)


def _replay_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    run = runtime.workflows.replay(params["run_id"])
    return Response.json(_workflow_json(run), 202)


def _branch_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"changes", "step"})
    changes = body.get("changes") or {}
    if not isinstance(changes, dict):
        raise ApiError(400, "invalid_request", "changes must be an object")
    run = runtime.workflows.branch(params["run_id"], changes, step=body.get("step"))
    return Response.json(_workflow_json(run), 202)


def _pause_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(_workflow_json(runtime.workflows.pause(params["run_id"])))


def _compare_workflow(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    other = request.query_one("with")
    if not other:
        raise ApiError(400, "invalid_request", "with is required", details={"field": "with"})
    return Response.json(runtime.workflows.compare(params["run_id"], other))


def _workflow_events(request: Request, params: dict[str, str], app: Application) -> StreamResponse:
    runtime = _runtime(app)
    run = runtime.workflows.require(params["run_id"])
    subscription = runtime.hub.subscribe({f"run:{run.id}"}, _last_event_id(request))
    terminal = run.status in ("succeeded", "failed", "cancelled")
    keepalive_s = app.settings.stream_keepalive_s

    def events() -> Any:
        try:
            while True:
                event = subscription.get(keepalive_s if not terminal else 0.01)
                if event is None:
                    if terminal:
                        break
                    yield keepalive()
                    continue
                yield event.to_sse()
                if event.event == "run.node" and terminal:
                    break
            current = runtime.workflow_store.get(run.id)
            status = current.status if current else "unknown"
            payload = json.dumps({"run_id": run.id, "status": status})
            yield f"event: run.status\ndata: {payload}\n\n".encode()
        finally:
            runtime.hub.unsubscribe(subscription)

    return StreamResponse(
        200,
        {"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store"},
        events(),
    )


def _meeting_trends(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json({"items": runtime.workflows.meeting_trends()})


def _memory_json(memory: Any) -> dict[str, Any]:
    return {
        "id": memory.id,
        "kind": memory.kind,
        "subject": memory.subject,
        "content": memory.content,
        "confidence": memory.confidence,
        "source_type": memory.source_type,
        "source_ref": memory.source_ref,
        "status": memory.status,
        "last_confirmed_at": memory.last_confirmed_at,
        "created_at": memory.created_at,
    }


def _list_memories(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    include_archived = request.query_one("archived") in ("true", "1")
    memories = runtime.services.memories.list(
        limit=int_query(request, "limit", 100, 1, 500),
        include_archived=include_archived,
    )
    return Response.json(
        {"items": [_memory_json(memory) for memory in memories], "count": len(memories)}
    )


def _remember(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(
        body,
        {"content", "kind", "subject", "source_type", "source_ref", "confidence"},
    )
    memory = runtime.services.memories.remember(
        content=body.get("content"),
        kind=str(body.get("kind", "fact")),
        subject=str(body.get("subject", "")),
        source_type=str(body.get("source_type", "user")),
        source_ref=str(body.get("source_ref", "")),
        confidence=float(body.get("confidence", 0.7)),
    )
    return Response.json(_memory_json(memory), 201)


def _explain_memory(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.services.memories.explain(params["memory_id"]))


def _update_memory(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"confidence", "status"})
    memory = runtime.services.memories.require(params["memory_id"])
    if "confidence" in body:
        memory = runtime.services.memories.set_confidence(memory.id, float(body["confidence"]))
    if "status" in body:
        status = str(body["status"])
        if status == "archived":
            memory = runtime.services.memories.archive(memory.id)
        elif status == "active":
            memory = runtime.services.memories.restore(memory.id)
        else:
            raise ApiError(400, "invalid_request", "status must be active or archived")
    return Response.json(_memory_json(memory))


def _forget_memory(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    runtime.services.memories.forget(params["memory_id"])
    return Response.empty(204)


def _cleanup_memories(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.services.memories.cleanup())


def _memory_conflicts(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    conflicts = runtime.services.memories.conflicts(request.query_one("status", "open") or "open")
    return Response.json({"items": conflicts, "count": len(conflicts)})


def _resolve_memory_conflict(
    request: Request, params: dict[str, str], app: Application
) -> Response:
    runtime = _runtime(app)
    try:
        conflict_id = int(params["conflict_id"])
    except ValueError as exc:
        raise ApiError(400, "invalid_request", "id must be a number") from exc
    if not runtime.services.memories.resolve_conflict(conflict_id):
        raise NotFoundError("memory conflict", params["conflict_id"])
    return Response.empty(204)


def _approval_json(approval: Any) -> dict[str, Any]:
    return {
        "id": approval.id,
        "assistant": approval.assistant,
        "action": approval.action,
        "args": approval.args,
        "reason": approval.reason,
        "status": approval.status,
        "conversation_id": approval.conversation_id,
        "result": approval.result,
        "created_at": approval.created_at,
        "decided_at": approval.decided_at,
    }


def _list_approvals(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    approvals = runtime.approvals.list(
        request.query_one("status", "pending") or "pending",
        limit=int_query(request, "limit", 50, 1, 200),
    )
    return Response.json(
        {"items": [_approval_json(item) for item in approvals], "count": len(approvals)}
    )


def _approve(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    try:
        approval, result = runtime.approvals.approve(params["approval_id"])
    except KeyError as exc:
        raise NotFoundError("approval", params["approval_id"]) from exc
    except ValueError as exc:
        raise ApiError(409, "not_pending", str(exc)) from exc
    return Response.json({"approval": _approval_json(approval), "result": result})


def _reject(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    try:
        approval = runtime.approvals.reject(params["approval_id"])
    except KeyError as exc:
        raise NotFoundError("approval", params["approval_id"]) from exc
    except ValueError as exc:
        raise ApiError(409, "not_pending", str(exc)) from exc
    return Response.json(_approval_json(approval))


def _audit_entries(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    entries = runtime.audit.entries(
        limit=int_query(request, "limit", 100, 1, 500),
        action=request.query_one("action"),
    )
    return Response.json({"items": entries, "count": len(entries)})


def _audit_verify(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.audit.verify())


def _list_alerts(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    alerts = runtime.alerts.list(
        request.query_one("status", "open") or "open",
        limit=int_query(request, "limit", 50, 1, 200),
    )
    return Response.json({"items": alerts, "count": len(alerts)})


def _ack_alert(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    try:
        alert_id = int(params["alert_id"])
    except ValueError as exc:
        raise ApiError(400, "invalid_request", "id must be a number") from exc
    if not runtime.alerts.acknowledge(alert_id):
        raise NotFoundError("alert", params["alert_id"])
    return Response.empty(204)


def _data_summary(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    return Response.json(runtime.data.summary())


def _data_export(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    include_files = request.query_one("files") in ("true", "1")
    return Response.json(runtime.data.export(include_files=include_files))


def _data_delete(request: Request, params: dict[str, str], app: Application) -> Response:
    runtime = _runtime(app)
    body = json_body(request)
    reject_unknown(body, {"confirm", "include_workspace_files"})
    try:
        result = runtime.data.purge(
            str(body.get("confirm", "")),
            include_workspace_files=bool(body.get("include_workspace_files", False)),
        )
    except ValueError as exc:
        raise ApiError(400, "confirmation_required", str(exc)) from exc
    return Response.json(result)
