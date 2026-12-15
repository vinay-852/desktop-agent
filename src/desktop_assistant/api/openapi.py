"""The OpenAPI document served at /api/openapi.json.

Hand-written rather than generated: the route set is small and fixed, and this keeps
the API description readable in review and free of build steps.
"""

from __future__ import annotations

from typing import Any

from desktop_assistant import __version__

ERROR_SCHEMA = {
    "type": "object",
    "properties": {
        "error": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
                "request_id": {"type": "string"},
                "details": {"type": "object"},
            },
            "required": ["code", "message", "request_id"],
        }
    },
}

TASK_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "details": {"type": "string"},
        "status": {"type": "string", "enum": ["open", "done", "cancelled"]},
        "priority": {"type": "integer", "minimum": 1, "maximum": 5},
        "project_id": {"type": ["string", "null"]},
        "due_at": {"type": ["string", "null"], "format": "date-time"},
        "completed_at": {"type": ["string", "null"], "format": "date-time"},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "deleted_at": {"type": ["string", "null"]},
        "version": {"type": "integer"},
    },
}

NOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "body": {"type": "string"},
        "project_id": {"type": ["string", "null"]},
        "created_at": {"type": "string"},
        "updated_at": {"type": "string"},
        "version": {"type": "integer"},
    },
}

EVENT_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "starts_at": {"type": "string", "format": "date-time"},
        "ends_at": {"type": ["string", "null"], "format": "date-time"},
        "location": {"type": "string"},
        "details": {"type": "string"},
        "series_id": {"type": ["string", "null"]},
        "recurrence_rule": {"type": ["object", "null"]},
        "original_start": {"type": ["string", "null"]},
        "cancelled": {"type": "boolean"},
        "version": {"type": "integer"},
    },
}

OCCURRENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "event_id": {"type": "string"},
        "series_id": {"type": ["string", "null"]},
        "title": {"type": "string"},
        "start": {"type": "string", "format": "date-time"},
        "end": {"type": ["string", "null"], "format": "date-time"},
        "local_start": {"type": "string"},
        "local_end": {"type": ["string", "null"]},
        "timezone": {"type": "string"},
        "location": {"type": "string"},
        "is_exception": {"type": "boolean"},
    },
}


def _json_body(schema: str) -> dict[str, Any]:
    return {
        "required": True,
        "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{schema}"}}},
    }


def _responses(ok: str = "200", schema: str | None = None) -> dict[str, Any]:
    response: dict[str, Any] = {"description": "successful response"}
    if schema:
        response["content"] = {
            "application/json": {"schema": {"$ref": f"#/components/schemas/{schema}"}}
        }
    return {
        ok: response,
        "400": {"description": "invalid request"},
        "401": {"description": "missing or invalid token"},
        "404": {"description": "not found"},
        "409": {"description": "version or idempotency conflict"},
        "429": {"description": "rate limited"},
    }


def openapi_document() -> dict[str, Any]:
    """Return the OpenAPI 3.1 description of the local API."""
    paths: dict[str, Any] = {
        "/api/v1/health": {
            "get": {
                "summary": "Liveness, versions and schema version",
                "responses": _responses(),
            }
        },
        "/api/v1/tasks": {
            "get": {
                "summary": "List tasks",
                "parameters": [
                    {"name": "status", "in": "query", "schema": {"type": "string"}},
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}},
                ],
                "responses": _responses(),
            },
            "post": {
                "summary": "Create a task",
                "requestBody": _json_body("TaskCreate"),
                "responses": _responses("201", "Task"),
            },
        },
        "/api/v1/tasks/{task_id}": {
            "get": {
                "summary": "Read a task",
                "parameters": [_path_param("task_id")],
                "responses": _responses(schema="Task"),
            },
            "patch": {
                "summary": "Change a task; send If-Match with the version",
                "parameters": [_path_param("task_id")],
                "requestBody": _json_body("TaskUpdate"),
                "responses": _responses(schema="Task"),
            },
            "delete": {
                "summary": "Soft-delete a task",
                "parameters": [_path_param("task_id")],
                "responses": _responses("204"),
            },
        },
        "/api/v1/tasks/{task_id}/complete": {
            "post": {
                "summary": "Mark a task done",
                "parameters": [_path_param("task_id")],
                "responses": _responses(schema="Task"),
            }
        },
        "/api/v1/tasks/{task_id}/reopen": {
            "post": {
                "summary": "Reopen a task",
                "parameters": [_path_param("task_id")],
                "responses": _responses(schema="Task"),
            }
        },
        "/api/v1/tasks/{task_id}/restore": {
            "post": {
                "summary": "Bring a deleted task back",
                "parameters": [_path_param("task_id")],
                "responses": _responses(schema="Task"),
            }
        },
        "/api/v1/tasks/{task_id}/history": {
            "get": {
                "summary": "Change history of a task",
                "parameters": [_path_param("task_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/notes": {
            "get": {"summary": "List notes", "responses": _responses()},
            "post": {
                "summary": "Create a note",
                "requestBody": _json_body("NoteCreate"),
                "responses": _responses("201", "Note"),
            },
        },
        "/api/v1/notes/{note_id}": {
            "get": {
                "summary": "Read a note",
                "parameters": [_path_param("note_id")],
                "responses": _responses(schema="Note"),
            },
            "patch": {
                "summary": "Change a note, or merge with base_version",
                "parameters": [_path_param("note_id")],
                "requestBody": _json_body("NoteUpdate"),
                "responses": _responses(schema="Note"),
            },
            "delete": {
                "summary": "Soft-delete a note",
                "parameters": [_path_param("note_id")],
                "responses": _responses("204"),
            },
        },
        "/api/v1/notes/{note_id}/restore": {
            "post": {
                "summary": "Bring a deleted note back",
                "parameters": [_path_param("note_id")],
                "responses": _responses(schema="Note"),
            }
        },
        "/api/v1/notes/{note_id}/history": {
            "get": {
                "summary": "Change history of a note",
                "parameters": [_path_param("note_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/calendar": {
            "get": {
                "summary": "Expand the calendar for a window, with clashes",
                "parameters": [
                    {
                        "name": "start",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    {"name": "end", "in": "query", "required": True, "schema": {"type": "string"}},
                    {"name": "tz", "in": "query", "schema": {"type": "string"}},
                ],
                "responses": _responses(),
            },
            "post": {
                "summary": "Create an event, or a series with recurrence",
                "requestBody": _json_body("EventCreate"),
                "responses": _responses("201", "Event"),
            },
        },
        "/api/v1/calendar/{event_id}": {
            "get": {
                "summary": "Read an event",
                "parameters": [_path_param("event_id")],
                "responses": _responses(schema="Event"),
            },
            "patch": {
                "summary": "Change an event or its rule",
                "parameters": [_path_param("event_id")],
                "requestBody": _json_body("EventUpdate"),
                "responses": _responses(schema="Event"),
            },
            "delete": {
                "summary": "Soft-delete an event",
                "parameters": [_path_param("event_id")],
                "responses": _responses("204"),
            },
        },
        "/api/v1/calendar/{event_id}/exceptions": {
            "post": {
                "summary": "Cancel or move one occurrence of a series",
                "parameters": [_path_param("event_id")],
                "requestBody": _json_body("EventException"),
                "responses": _responses("201", "Event"),
            }
        },
        "/api/v1/search": {
            "get": {
                "summary": "Search notes, tasks and messages",
                "parameters": [
                    {"name": "q", "in": "query", "required": True, "schema": {"type": "string"}},
                    {"name": "kind", "in": "query", "schema": {"type": "string"}},
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}},
                ],
                "responses": _responses(),
            }
        },
        "/api/v1/workspaces": {
            "get": {
                "summary": "List the folders the assistant may touch",
                "responses": _responses(),
            }
        },
        "/api/v1/files": {
            "get": {
                "summary": "List a directory inside a workspace",
                "parameters": [
                    {
                        "name": "workspace",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    _query_param("path"),
                ],
                "responses": _responses(),
            }
        },
        "/api/v1/files/content": {
            "get": {
                "summary": "Read a file",
                "parameters": [
                    {
                        "name": "workspace",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    _query_param("path", True),
                ],
                "responses": {"200": {"description": "file content"}},
            },
            "put": {
                "summary": "Write a file atomically inside a workspace",
                "parameters": [
                    {
                        "name": "workspace",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    _query_param("path", True),
                ],
                "responses": _responses("201"),
            },
            "delete": {
                "summary": "Delete a file",
                "parameters": [
                    {
                        "name": "workspace",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                    _query_param("path", True),
                ],
                "responses": _responses("204"),
            },
        },
        "/api/v1/hooks": {
            "get": {
                "summary": "Configured hook endpoints and recent deliveries",
                "responses": _responses(),
            }
        },
        "/api/v1/jobs": {
            "get": {
                "summary": "List background jobs",
                "parameters": [
                    _query_param("status"),
                    _query_param("kind"),
                    _query_param("limit"),
                ],
                "responses": _responses(),
            }
        },
        "/api/v1/jobs/{job_id}": {
            "get": {
                "summary": "Read a job and its attempts",
                "parameters": [_path_param("job_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/jobs/{job_id}/cancel": {
            "post": {
                "summary": "Cancel a queued or running job",
                "parameters": [_path_param("job_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/jobs/{job_id}/retry": {
            "post": {
                "summary": "Requeue a dead or failed job",
                "parameters": [_path_param("job_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/jobs/{job_id}/events": {
            "get": {
                "summary": "Live progress for one job (Server-Sent Events)",
                "parameters": [_path_param("job_id")],
                "responses": {"200": {"description": "text/event-stream"}},
            }
        },
        "/api/v1/streams": {
            "post": {
                "summary": "Start a streamed answer and get its events URL",
                "responses": _responses("202"),
            }
        },
        "/api/v1/events": {
            "get": {
                "summary": "One live feed for all background work (Server-Sent Events)",
                "responses": {"200": {"description": "text/event-stream"}},
            }
        },
        "/api/v1/queue": {
            "get": {"summary": "Queue counts, workers and pause state", "responses": _responses()}
        },
        "/api/v1/queue/pause": {
            "post": {"summary": "Pause one kind, or everything", "responses": _responses()}
        },
        "/api/v1/queue/resume": {
            "post": {"summary": "Resume one kind, or everything", "responses": _responses()}
        },
        "/api/v1/uploads": {
            "post": {
                "summary": "Open a resumable upload",
                "responses": _responses("201"),
            }
        },
        "/api/v1/uploads/{upload_id}": {
            "get": {
                "summary": "Read upload state and the next offset",
                "parameters": [_path_param("upload_id")],
                "responses": _responses(),
            },
            "put": {
                "summary": "Append a chunk at an explicit offset",
                "parameters": [_path_param("upload_id"), _query_param("offset", True)],
                "responses": _responses(),
            },
            "delete": {
                "summary": "Cancel an upload and delete its temporary file",
                "parameters": [_path_param("upload_id")],
                "responses": _responses("204"),
            },
        },
        "/api/v1/uploads/{upload_id}/complete": {
            "post": {
                "summary": "Verify the upload, store it and queue its import",
                "parameters": [_path_param("upload_id")],
                "responses": _responses("201"),
            }
        },
        "/api/v1/schedules": {
            "get": {"summary": "List schedules", "responses": _responses()},
            "post": {
                "summary": "Create a one-off or repeating schedule",
                "responses": _responses("201"),
            },
        },
        "/api/v1/schedules/{schedule_id}": {
            "delete": {
                "summary": "Delete a schedule",
                "parameters": [_path_param("schedule_id")],
                "responses": _responses("204"),
            }
        },
        "/api/v1/schedules/{schedule_id}/run": {
            "post": {
                "summary": "Run a schedule now",
                "parameters": [_path_param("schedule_id")],
                "responses": _responses("202"),
            }
        },
        "/api/v1/briefing": {
            "get": {
                "summary": "Today's briefing, cached until the data changes",
                "parameters": [_query_param("tz")],
                "responses": _responses(),
            }
        },
        "/api/v1/models": {
            "get": {"summary": "Models, prices and the current default", "responses": _responses()},
            "post": {"summary": "Register a model", "responses": _responses("201")},
        },
        "/api/v1/models/{name}": {
            "patch": {
                "summary": "Change a model's price, strength or enabled flag",
                "parameters": [_path_param("name")],
                "responses": _responses(),
            }
        },
        "/api/v1/providers": {
            "get": {"summary": "Providers and whether their key is set", "responses": _responses()}
        },
        "/api/v1/default-model": {
            "post": {
                "summary": "Choose the default model; confirm when warned",
                "responses": _responses(),
            }
        },
        "/api/v1/costs": {
            "get": {
                "summary": "Spend so far, overall and per model",
                "parameters": [_query_param("since"), _query_param("until")],
                "responses": _responses(),
            }
        },
        "/api/v1/llm/calls": {
            "get": {
                "summary": "Recent model attempts with tokens and cost",
                "parameters": [_query_param("limit"), _query_param("model")],
                "responses": _responses(),
            }
        },
        "/api/v1/conversations": {
            "get": {"summary": "List conversations", "responses": _responses()},
            "post": {"summary": "Start a conversation", "responses": _responses("201")},
        },
        "/api/v1/conversations/{conversation_id}": {
            "get": {
                "summary": "One conversation with its messages",
                "parameters": [_path_param("conversation_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/conversations/{conversation_id}/messages": {
            "get": {
                "summary": "Messages in a conversation",
                "parameters": [_path_param("conversation_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/assistants": {
            "get": {"summary": "The built-in assistants", "responses": _responses()}
        },
        "/api/v1/assistants/{assistant}/messages": {
            "post": {
                "summary": "Send one message to an assistant",
                "parameters": [_path_param("assistant")],
                "responses": _responses(),
            }
        },
        "/api/v1/index/scan": {
            "post": {
                "summary": "Index a workspace as a background job",
                "responses": _responses("202"),
            }
        },
        "/api/v1/index": {
            "get": {
                "summary": "Index status: documents, chunks and FTS health",
                "parameters": [_query_param("workspace")],
                "responses": _responses(),
            }
        },
        "/api/v1/index/rebuild": {
            "post": {"summary": "Drop and rebuild one workspace", "responses": _responses("202")}
        },
        "/api/v1/index/repair": {
            "post": {"summary": "Rebuild the full-text index", "responses": _responses()}
        },
        "/api/v1/documents": {
            "get": {
                "summary": "Indexed documents",
                "parameters": [_query_param("workspace"), _query_param("status")],
                "responses": _responses(),
            }
        },
        "/api/v1/documents/{document_id}": {
            "get": {
                "summary": "One indexed document",
                "parameters": [_path_param("document_id")],
                "responses": _responses(),
            }
        },
        "/api/v1/knowledge/search": {
            "post": {"summary": "Ranked passages with the reasons", "responses": _responses()}
        },
        "/api/v1/knowledge/ask": {
            "post": {"summary": "Answer from documents, with sources", "responses": _responses()}
        },
        "/api/v1/contradictions": {
            "get": {
                "summary": "Detected contradictions",
                "parameters": [_query_param("status")],
                "responses": _responses(),
            }
        },
        "/api/v1/contradictions/{contradiction_id}/dismiss": {
            "post": {
                "summary": "Mark a contradiction as reviewed",
                "parameters": [_path_param("contradiction_id")],
                "responses": _responses("204"),
            }
        },
        "/api/v1/eval/questions": {
            "get": {"summary": "The retrieval evaluation set", "responses": _responses()},
            "post": {"summary": "Add an evaluation question", "responses": _responses("201")},
        },
        "/api/v1/eval/run": {
            "post": {"summary": "Measure recall@k and MRR", "responses": _responses()}
        },
        "/api/v1/eval/runs": {
            "get": {"summary": "Past retrieval scores", "responses": _responses()}
        },
        "/api/v1/cache": {
            "get": {"summary": "Cache entry counts", "responses": _responses()},
            "delete": {
                "summary": "Drop cache entries by namespace or key",
                "parameters": [_query_param("namespace"), _query_param("key")],
                "responses": _responses(),
            },
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Local Desktop Assistant API",
            "version": __version__,
            "description": (
                "A local, single-user API. Authenticate with 'Authorization: Bearer <token>'. "
                "Writes accept an Idempotency-Key header; updates accept If-Match with the "
                "record version."
            ),
        },
        "servers": [{"url": "http://127.0.0.1:8765"}],
        "components": {
            "securitySchemes": {
                "bearer": {"type": "http", "scheme": "bearer"},
            },
            "schemas": {
                "Task": TASK_SCHEMA,
                "TaskCreate": {
                    "type": "object",
                    "required": ["title"],
                    "properties": {
                        "title": {"type": "string"},
                        "details": {"type": "string"},
                        "priority": {"type": "integer", "minimum": 1, "maximum": 5},
                        "due_at": {"type": "string", "format": "date-time"},
                        "project_id": {"type": ["string", "null"]},
                    },
                },
                "TaskUpdate": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "details": {"type": "string"},
                        "status": {"type": "string", "enum": ["open", "done", "cancelled"]},
                        "priority": {"type": "integer"},
                        "due_at": {"type": ["string", "null"]},
                        "version": {"type": "integer"},
                    },
                },
                "Note": NOTE_SCHEMA,
                "NoteCreate": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "body": {"type": "string"},
                        "project_id": {"type": ["string", "null"]},
                    },
                },
                "NoteUpdate": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "body": {"type": "string"},
                        "base_version": {"type": "integer"},
                        "version": {"type": "integer"},
                    },
                },
                "Event": EVENT_SCHEMA,
                "EventCreate": {
                    "type": "object",
                    "required": ["title", "starts_at"],
                    "properties": {
                        "title": {"type": "string"},
                        "starts_at": {"type": "string", "format": "date-time"},
                        "ends_at": {"type": "string", "format": "date-time"},
                        "location": {"type": "string"},
                        "details": {"type": "string"},
                        "recurrence": {
                            "type": "object",
                            "properties": {
                                "freq": {"type": "string", "enum": ["daily", "weekly", "monthly"]},
                                "interval": {"type": "integer"},
                                "count": {"type": "integer"},
                                "until": {"type": "string", "format": "date-time"},
                                "byweekday": {"type": "array", "items": {"type": "string"}},
                                "timezone": {"type": "string"},
                            },
                        },
                    },
                },
                "EventUpdate": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "starts_at": {"type": "string"},
                        "ends_at": {"type": ["string", "null"]},
                        "location": {"type": "string"},
                        "details": {"type": "string"},
                        "recurrence": {"type": ["object", "null"]},
                        "version": {"type": "integer"},
                    },
                },
                "EventException": {
                    "type": "object",
                    "required": ["original_start"],
                    "properties": {
                        "original_start": {"type": "string", "format": "date-time"},
                        "cancelled": {"type": "boolean"},
                        "starts_at": {"type": "string", "format": "date-time"},
                        "ends_at": {"type": "string", "format": "date-time"},
                        "title": {"type": "string"},
                        "location": {"type": "string"},
                    },
                },
                "Occurrence": OCCURRENCE_SCHEMA,
                "Error": ERROR_SCHEMA,
            },
        },
        "security": [{"bearer": []}],
        "paths": paths,
    }


def _path_param(name: str) -> dict[str, Any]:
    return {"name": name, "in": "path", "required": True, "schema": {"type": "string"}}


def _query_param(name: str, required: bool = False) -> dict[str, Any]:
    return {"name": name, "in": "query", "required": required, "schema": {"type": "string"}}
