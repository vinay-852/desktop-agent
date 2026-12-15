"""The job kinds the assistant knows how to run.

Handlers are plain functions taking a :class:`JobContext`; they do not know about
HTTP. Long ones check for cancellation at each step and report progress, which is
what makes the live feed and the cancel button useful.
"""

from __future__ import annotations

import json
import time
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from desktop_assistant.errors import ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.recurrence import parse_instant, to_iso

if TYPE_CHECKING:  # pragma: no cover - typing only
    from desktop_assistant.jobs.runner import JobContext

MAX_IMPORT_LINES = 20_000


def demo_stream(ctx: JobContext) -> dict[str, Any]:
    """Emit a text answer word by word, as a long model reply would arrive."""
    chunks = int(ctx.job.payload.get("chunks", 12))
    delay = float(ctx.job.payload.get("delay_s", 0.05))
    text = str(ctx.job.payload.get("text", "The assistant is working through this request."))
    words = text.split() or ["..."]
    for index in range(chunks):
        ctx.check_cancelled()
        ctx.emit("chunk", {"index": index, "text": words[index % len(words)] + " "})
        ctx.progress((index + 1) / chunks)
        time.sleep(max(delay, 0.0))
    return {"chunks": chunks, "text": text}


def import_notes(ctx: JobContext) -> dict[str, Any]:
    """Turn an uploaded JSON or JSON-lines file into notes, skipping bad lines."""
    workspace = str(ctx.job.payload["workspace"])
    path = str(ctx.job.payload["path"])
    data = ctx.services.files.read(workspace, path, max_bytes=ctx.settings.max_upload_bytes)
    records = _records(data)
    imported = 0
    skipped = 0
    # One transaction for the whole import: a retry after a failure starts from a
    # clean slate instead of importing the first half twice.
    with ctx.services.storage.db.transaction():
        for index, record in enumerate(records[:MAX_IMPORT_LINES]):
            ctx.check_cancelled()
            title = str(record.get("title", "") or "")[:500]
            body = record.get("body", record.get("text", ""))
            if not isinstance(body, str):
                skipped += 1
                continue
            ctx.services.notes.create(title=title, body=body[:1_000_000])
            imported += 1
            if index % 25 == 0:
                ctx.progress(imported / max(len(records), 1))
    return {"imported": imported, "skipped": skipped, "lines": len(records)}


def _records(data: bytes) -> list[dict[str, Any]]:
    """Parse a JSON array or JSON-lines document, skipping malformed lines."""
    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"file is not valid JSON: {exc}", field="path") from exc
        return [item for item in payload if isinstance(item, dict)]
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def compose_briefing(
    services: Any, timezone: str = "UTC", now: str | None = None
) -> dict[str, Any]:
    """Build the morning briefing text from open tasks and today's calendar."""
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError(f"unknown time zone {timezone!r}", field="timezone") from exc
    moment = parse_instant(now) if now else parse_instant(utc_now_iso())
    local = moment.astimezone(zone)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    start_utc, end_utc = to_iso(day_start), to_iso(day_end)
    view = services.calendar.between(start=start_utc, end=end_utc, timezone=timezone)
    open_tasks = [task for task in services.tasks.list(limit=200) if task.status == "open"]
    due_today = [task for task in open_tasks if task.due_at and start_utc <= task.due_at < end_utc]
    lines = [f"Briefing for {local.date().isoformat()} ({timezone})", ""]
    lines.append(f"Open tasks: {len(open_tasks)} ({len(due_today)} due today)")
    for task in due_today[:10]:
        lines.append(f"- {task.title}")
    lines.append("")
    lines.append(f"Events today: {len(view.occurrences)}")
    for occurrence in view.occurrences[:10]:
        lines.append(f"- {occurrence.local_start[11:16]} {occurrence.title}")
    if view.conflicts:
        lines.append("")
        lines.append(f"Clashes: {len(view.conflicts)}")
    return {
        "date": local.date().isoformat(),
        "timezone": timezone,
        "text": "\n".join(lines),
        "open_tasks": len(open_tasks),
        "due_tasks": len(due_today),
        "events": len(view.occurrences),
        "conflicts": len(view.conflicts),
    }


def briefing_daily(ctx: JobContext) -> dict[str, Any]:
    """Compose the briefing and leave it as a note, once per day."""
    timezone = str(ctx.job.payload.get("timezone", "UTC"))
    briefing = compose_briefing(ctx.services, timezone)
    title = f"Daily briefing {briefing['date']}"
    existing = [note for note in ctx.services.notes.list(limit=200) if note.title == title]
    if existing:
        ctx.services.notes.update(existing[0].id, body=briefing["text"])
        briefing["note_id"] = existing[0].id
    else:
        note = ctx.services.notes.create(title=title, body=briefing["text"])
        briefing["note_id"] = note.id
    ctx.emit("briefing", {"date": briefing["date"], "note_id": briefing["note_id"]})
    return briefing


def reminder(ctx: JobContext) -> dict[str, Any]:
    """Announce a reminder on the live feed and to the configured hooks."""
    text = str(ctx.job.payload.get("text", "Reminder"))
    ctx.services.bus.publish("reminder.due", {"text": text})
    ctx.emit("reminder", {"text": text})
    return {"text": text}


def file_process(ctx: JobContext) -> dict[str, Any]:
    """Placeholder processing for a non-import upload; records what arrived."""
    return {
        "workspace": ctx.job.payload.get("workspace"),
        "path": ctx.job.payload.get("path"),
        "size": ctx.job.payload.get("size"),
    }


def index_folder(ctx: JobContext) -> dict[str, Any]:
    """Index or reindex a workspace through the knowledge service."""
    knowledge = getattr(ctx.services, "knowledge", None)
    if knowledge is None:
        raise RuntimeError("knowledge is not configured in this process")
    workspace = str(ctx.job.payload["workspace"])
    path = str(ctx.job.payload.get("path", ""))
    summary = knowledge.index(
        workspace,
        path,
        progress=lambda value: ctx.progress(value),
        check_cancel=ctx.check_cancelled,
    )
    monitor = getattr(ctx.services, "monitor", None)
    if monitor is not None:
        monitor.after_index(
            int(summary.get("indexed", 0))
            + int(summary.get("unchanged", 0))
            + int(summary.get("skipped", 0))
        )
    return summary


def rebuild_index(ctx: JobContext) -> dict[str, Any]:
    """Drop and rebuild one workspace's index."""
    knowledge = getattr(ctx.services, "knowledge", None)
    if knowledge is None:
        raise RuntimeError("knowledge is not configured in this process")
    workspace = str(ctx.job.payload["workspace"])
    ctx.check_cancelled()
    return knowledge.rebuild(workspace)


def workflow_run(ctx: JobContext) -> dict[str, Any]:
    """Run or resume a durable workflow."""
    runner = getattr(ctx.services, "workflows", None)
    if runner is None:
        raise RuntimeError("workflows are not configured in this process")
    ctx.check_cancelled()
    return runner.execute(ctx.job.payload["run_id"])


DEFAULT_HANDLERS = {
    "workflow.run": workflow_run,
    "index.folder": index_folder,
    "index.rebuild": rebuild_index,
    "demo.stream": demo_stream,
    "import.notes": import_notes,
    "briefing.daily": briefing_daily,
    "reminder": reminder,
    "file.process": file_process,
}
