"""The actions an assistant may take, executed through the M3 services.

Tools are declared once and shared by every assistant; the model only sees the names,
descriptions and arguments, and a tool always runs through the service layer so the
same rules, history and hooks apply as for an API caller.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from desktop_assistant.errors import AssistantError, ValidationError
from desktop_assistant.services import Services


@dataclass(frozen=True)
class Tool:
    """One callable capability."""

    name: str
    description: str
    args: dict[str, str]
    required: tuple[str, ...]
    handler: Callable[[Services, dict[str, Any]], dict[str, Any]]


def _create_event(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    event = services.calendar.create(
        title=args["title"],
        starts_at=args["starts_at"],
        ends_at=args.get("ends_at"),
        location=args.get("location", ""),
        details=args.get("details", ""),
        recurrence=args.get("recurrence"),
    )
    return {"event_id": event.id, "title": event.title, "starts_at": event.starts_at}


def _move_event(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    changes: dict[str, Any] = {"starts_at": args["starts_at"]}
    if args.get("ends_at"):
        changes["ends_at"] = args["ends_at"]
    event = services.calendar.update(args["event_id"], **changes)
    return {"event_id": event.id, "starts_at": event.starts_at, "ends_at": event.ends_at}


def _cancel_event(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    event = services.calendar.delete(args["event_id"])
    return {"event_id": event.id, "status": "cancelled"}


def _list_events(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    view = services.calendar.between(
        start=args["start"], end=args["end"], timezone=args.get("tz", "UTC")
    )
    return {
        "items": [
            {
                "event_id": item.event_id,
                "title": item.title,
                "start": item.start,
                "local_start": item.local_start,
            }
            for item in view.occurrences[:20]
        ],
        "conflicts": len(view.conflicts),
    }


def _create_task(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    task = services.tasks.create(
        title=args["title"],
        due_at=args.get("due_at"),
        priority=args.get("priority", 3),
        details=args.get("details", ""),
    )
    return {"task_id": task.id, "title": task.title, "status": task.status}


def _complete_task(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    task = services.tasks.complete(args["task_id"])
    return {"task_id": task.id, "status": task.status}


def _list_tasks(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    tasks = services.tasks.list(status=args.get("status"), limit=20)
    return {
        "items": [
            {"task_id": task.id, "title": task.title, "status": task.status, "due_at": task.due_at}
            for task in tasks
        ]
    }


def _remember(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    memory = services.memories.remember(
        content=args["content"],
        kind=args.get("kind", "preference"),
        subject=args.get("subject", ""),
    )
    return {"memory_id": memory.id, "content": memory.content}


def _forget(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    memory = services.memories.forget(args["memory_id"])
    return {"memory_id": memory.id, "status": "forgotten"}


def _recall(services: Services, args: dict[str, Any]) -> dict[str, Any]:
    memories = services.memories.recall(args.get("query"), limit=10)
    return {"items": [{"memory_id": item.id, "content": item.content} for item in memories]}


TOOLS: dict[str, Tool] = {
    "create_event": Tool(
        "create_event",
        "Create a calendar event. Times are ISO-8601 with an offset, for example "
        "2026-12-20T09:00:00Z.",
        {"title": "event title", "starts_at": "ISO-8601 start", "ends_at": "ISO-8601 end"},
        ("title", "starts_at"),
        _create_event,
    ),
    "move_event": Tool(
        "move_event",
        "Move an existing event to a new start (and optionally end).",
        {"event_id": "the event id", "starts_at": "new ISO-8601 start", "ends_at": "new end"},
        ("event_id", "starts_at"),
        _move_event,
    ),
    "cancel_event": Tool(
        "cancel_event",
        "Cancel an existing event.",
        {"event_id": "the event id"},
        ("event_id",),
        _cancel_event,
    ),
    "list_events": Tool(
        "list_events",
        "List events in a window, expanded for recurring series.",
        {"start": "ISO-8601 window start", "end": "ISO-8601 window end", "tz": "time zone"},
        ("start", "end"),
        _list_events,
    ),
    "create_task": Tool(
        "create_task",
        "Create a task, optionally with a due date and priority (1 highest, 5 lowest).",
        {"title": "task title", "due_at": "ISO-8601 due time", "priority": "1-5"},
        ("title",),
        _create_task,
    ),
    "complete_task": Tool(
        "complete_task",
        "Mark a task done.",
        {"task_id": "the task id"},
        ("task_id",),
        _complete_task,
    ),
    "list_tasks": Tool(
        "list_tasks",
        "List tasks, optionally filtered by status (open, done, cancelled).",
        {"status": "open, done or cancelled"},
        (),
        _list_tasks,
    ),
    "forget": Tool(
        "forget",
        "Delete a remembered fact the user no longer wants kept.",
        {"memory_id": "the memory id"},
        ("memory_id",),
        _forget,
    ),
    "remember": Tool(
        "remember",
        "Remember a lasting preference or fact about the user.",
        {"content": "what to remember", "kind": "preference or fact", "subject": "short topic"},
        ("content",),
        _remember,
    ),
    "recall": Tool(
        "recall",
        "Look up previously remembered facts.",
        {"query": "words to look for"},
        (),
        _recall,
    ),
}


def catalogue(names: Iterable[str]) -> list[dict[str, Any]]:
    """Return the JSON description of the tools an assistant may use."""
    return [
        {
            "name": TOOLS[name].name,
            "description": TOOLS[name].description,
            "arguments": TOOLS[name].args,
            "required": list(TOOLS[name].required),
        }
        for name in names
        if name in TOOLS
    ]


def execute(services: Services, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Run one tool, returning an error object instead of raising into the agent."""
    tool = TOOLS.get(name)
    if tool is None:
        return {"error": f"unknown tool {name!r}"}
    payload = dict(args or {})
    missing = [field for field in tool.required if field not in payload]
    if missing:
        return {"error": f"missing argument(s): {', '.join(missing)}"}
    try:
        return tool.handler(services, payload)
    except ValidationError as exc:
        return {"error": str(exc)}
    except AssistantError as exc:
        return {"error": str(exc)}


def describe_result(result: dict[str, Any]) -> str:
    """Render a tool result for the model's next step."""
    return json.dumps(result, sort_keys=True, default=str)[:2000]
