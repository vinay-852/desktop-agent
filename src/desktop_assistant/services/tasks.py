"""Task rules: creation, edits, completion and change notifications."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from desktop_assistant.errors import ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.base import (
    Service,
    optional_text,
    require_choice,
    require_instant,
    require_int,
    require_text,
)
from desktop_assistant.services.recurrence import to_iso
from desktop_assistant.storage.models import ChangeRecord, Task

TASK_STATUSES: tuple[str, ...] = ("open", "done", "cancelled")
EDITABLE: frozenset[str] = frozenset(
    {"title", "details", "priority", "due_at", "status", "project_id", "completed_at"}
)


class TaskService(Service):
    """Application rules for tasks, independent of how they are called."""

    def create(
        self,
        *,
        title: Any,
        details: Any = "",
        priority: Any = 3,
        due_at: Any = None,
        project_id: Any = None,
        actor: str | None = None,
    ) -> Task:
        """Create a task, rejecting anything the rules do not allow."""
        fields: dict[str, Any] = {
            "title": require_text(title, "title", max_length=500),
            "details": require_text(
                details, "details", max_length=100_000, allow_empty=True, strip=False
            ),
            "priority": require_int(priority, "priority", minimum=1, maximum=5),
            "project_id": optional_text(project_id, "project_id", max_length=64),
            "due_at": to_iso(require_instant(due_at, "due_at")) if due_at else None,
        }
        task = self.storage.tasks.create(actor=actor, **fields)
        self._publish("task.created", {"task": asdict(task)})
        return task

    def update(
        self,
        task_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        **changes: Any,
    ) -> Task:
        """Apply validated changes, keeping status and completion time consistent."""
        unknown = set(changes) - EDITABLE
        if unknown:
            raise ValidationError(f"cannot change {', '.join(sorted(unknown))}", field="changes")
        if "title" in changes:
            changes["title"] = require_text(changes["title"], "title", max_length=500)
        if "details" in changes:
            changes["details"] = require_text(
                changes["details"],
                "details",
                max_length=100_000,
                allow_empty=True,
                strip=False,
            )
        if "priority" in changes:
            changes["priority"] = require_int(changes["priority"], "priority", minimum=1, maximum=5)
        if "due_at" in changes:
            changes["due_at"] = (
                to_iso(require_instant(changes["due_at"], "due_at")) if changes["due_at"] else None
            )
        if "status" in changes:
            status = require_choice(changes["status"], "status", TASK_STATUSES)
            changes["status"] = status
            if status == "done" and "completed_at" not in changes:
                changes["completed_at"] = utc_now_iso()
            if status == "open":
                changes["completed_at"] = None
        task = self.storage.tasks.update(
            task_id, expected_version=expected_version, actor=actor, **changes
        )
        self._publish("task.updated", {"task": asdict(task)})
        return task

    def complete(
        self, task_id: str, *, expected_version: int | None = None, actor: str | None = None
    ) -> Task:
        """Mark a task done and announce the completion."""
        task = self.update(task_id, expected_version=expected_version, actor=actor, status="done")
        self._publish("task.completed", {"task": asdict(task)})
        return task

    def reopen(
        self, task_id: str, *, expected_version: int | None = None, actor: str | None = None
    ) -> Task:
        """Reopen a completed task and clear its completion time."""
        task = self.update(task_id, expected_version=expected_version, actor=actor, status="open")
        self._publish("task.reopened", {"task": asdict(task)})
        return task

    def get(self, task_id: str) -> Task:
        """Return one task or raise ``NotFoundError``."""
        return self.storage.tasks.require(task_id)

    def list(self, *, status: str | None = None, limit: int = 50, offset: int = 0) -> list[Task]:
        """List tasks, optionally filtered by status."""
        filters = {"status": require_choice(status, "status", TASK_STATUSES)} if status else {}
        return self.storage.tasks.list(limit=limit, offset=offset, **filters)

    def delete(self, task_id: str, *, actor: str | None = None) -> Task:
        """Soft-delete a task."""
        task = self.storage.tasks.delete(task_id, actor=actor)
        self._publish("task.deleted", {"task": asdict(task)})
        return task

    def restore(self, task_id: str, *, actor: str | None = None) -> Task:
        """Bring a deleted task back."""
        task = self.storage.tasks.restore(task_id, actor=actor)
        self._publish("task.restored", {"task": asdict(task)})
        return task

    def history(self, task_id: str) -> list[ChangeRecord]:
        """Return the change history of a task."""
        return self.storage.tasks.history(task_id)
