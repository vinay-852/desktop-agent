"""Request parsing and response shapes for the API.

Create, update and read share one representation here because the stored records are
already validated by the service layer; what this module adds is JSON structure,
unknown-field rejection and HTTP metadata such as ETags.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from desktop_assistant.api.app import Request
from desktop_assistant.api.errors import ApiError
from desktop_assistant.jobs.models import Job, JobRun, Schedule, Upload
from desktop_assistant.llm.calls import CallRecord
from desktop_assistant.llm.registry import ModelRecord
from desktop_assistant.services.calendar import CalendarConflict, CalendarOccurrence
from desktop_assistant.storage.models import (
    ChangeRecord,
    Conversation,
    Event,
    Message,
    Note,
    SearchHit,
    Task,
)


def json_body(request: Request) -> dict[str, Any]:
    """Parse a JSON object body, accepting an empty body as an empty object."""
    if not request.body:
        return {}
    media_type = request.header("content-type").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise ApiError(
            415, "unsupported_media_type", "send the body as Content-Type: application/json"
        )
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ApiError(400, "invalid_json", "request body is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_json", "request body must be a JSON object")
    return payload


def reject_unknown(body: dict[str, Any], allowed: set[str] | frozenset[str]) -> None:
    """Refuse fields the endpoint does not accept, instead of ignoring them."""
    unknown = sorted(set(body) - set(allowed))
    if unknown:
        raise ApiError(
            400,
            "unknown_field",
            f"unknown field(s): {', '.join(unknown)}",
            details={"fields": unknown},
        )


def expected_version(request: Request, body: dict[str, Any]) -> int | None:
    """Read the version from If-Match or the body, refusing a disagreement."""
    header = request.header("if-match").strip()
    body_version = body.get("version")
    if body_version is not None and (
        isinstance(body_version, bool) or not isinstance(body_version, int)
    ):
        raise ApiError(400, "invalid_version", "version must be an integer")
    if not header:
        return body_version
    if header.startswith("W/"):
        header = header[2:].strip()
    try:
        header_version = int(header.strip('"'))
    except ValueError as exc:
        raise ApiError(400, "invalid_if_match", "If-Match must be a version number") from exc
    if body_version is not None and body_version != header_version:
        raise ApiError(
            400,
            "version_mismatch",
            "If-Match and the body disagree about the version",
        )
    return header_version


def int_query(request: Request, name: str, default: int, minimum: int, maximum: int) -> int:
    """Read a bounded integer query parameter."""
    raw = request.query_one(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ApiError(
            400, "invalid_query", f"{name} must be an integer", details={"field": name}
        ) from exc
    if not minimum <= value <= maximum:
        raise ApiError(
            400,
            "invalid_query",
            f"{name} must be between {minimum} and {maximum}",
            details={"field": name},
        )
    return value


def required_query(request: Request, name: str) -> str:
    """Read a required non-empty query parameter."""
    value = request.query_one(name)
    if not value:
        raise ApiError(400, "invalid_query", f"{name} is required", details={"field": name})
    return value


def task_json(task: Task) -> dict[str, Any]:
    """Serialize a task."""
    return asdict(task)


def note_json(note: Note) -> dict[str, Any]:
    """Serialize a note."""
    return asdict(note)


def event_json(event: Event) -> dict[str, Any]:
    """Serialize an event or series master."""
    return asdict(event)


def change_json(change: ChangeRecord) -> dict[str, Any]:
    """Serialize one history entry."""
    return asdict(change)


def hit_json(hit: SearchHit) -> dict[str, Any]:
    """Serialize one search hit."""
    return asdict(hit)


def job_json(job: Job) -> dict[str, Any]:
    """Serialize one job."""
    return asdict(job)


def job_run_json(run: JobRun) -> dict[str, Any]:
    """Serialize one job attempt."""
    return asdict(run)


def upload_json(upload: Upload) -> dict[str, Any]:
    """Serialize one upload."""
    return asdict(upload)


def schedule_json(schedule: Schedule) -> dict[str, Any]:
    """Serialize one schedule."""
    return asdict(schedule)


def model_json(model: ModelRecord, *, key_configured: bool) -> dict[str, Any]:
    """Serialize a model; never includes a key, only whether one is configured."""
    return {**asdict(model), "key_configured": key_configured}


def call_json(call: CallRecord) -> dict[str, Any]:
    """Serialize one model call attempt."""
    return asdict(call)


def conversation_json(conversation: Conversation) -> dict[str, Any]:
    """Serialize a conversation."""
    return asdict(conversation)


def message_json(message: Message) -> dict[str, Any]:
    """Serialize one conversation message."""
    return asdict(message)


def occurrence_json(occurrence: CalendarOccurrence) -> dict[str, Any]:
    """Serialize one calendar occurrence."""
    return occurrence.to_dict()


def conflict_json(conflict: CalendarConflict) -> dict[str, Any]:
    """Serialize one calendar clash."""
    return conflict.to_dict()


def collection(items: list[Any], serializer: Any) -> dict[str, Any]:
    """Wrap a list in the standard collection shape."""
    return {"items": [serializer(item) for item in items], "count": len(items)}
