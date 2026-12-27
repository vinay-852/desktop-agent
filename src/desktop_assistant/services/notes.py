"""Note rules, including the merge used when two writers edit the same note."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from desktop_assistant.errors import ValidationError
from desktop_assistant.services.base import Service, optional_text, require_text
from desktop_assistant.storage.models import ChangeRecord, Note

MAX_BODY = 1_000_000
EDITABLE: frozenset[str] = frozenset({"title", "body", "project_id", "pinned"})


class NoteService(Service):
    """Application rules for notes."""

    def create(
        self,
        *,
        title: Any = "",
        body: Any = "",
        project_id: Any = None,
        pinned: Any = False,
        actor: str | None = None,
    ) -> Note:
        """Create a note."""
        note = self.storage.notes.create(
            actor=actor,
            title=require_text(title, "title", max_length=500, allow_empty=True),
            body=require_text(body, "body", max_length=MAX_BODY, allow_empty=True, strip=False),
            project_id=optional_text(project_id, "project_id", max_length=64),
            pinned=1 if pinned else 0,
        )
        self._publish("note.created", {"note": asdict(note)})
        return note

    def update(
        self,
        note_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        **changes: Any,
    ) -> Note:
        """Apply validated changes to a note."""
        unknown = set(changes) - EDITABLE
        if unknown:
            raise ValidationError(f"cannot change {', '.join(sorted(unknown))}", field="changes")
        if "pinned" in changes:
            changes["pinned"] = 1 if changes["pinned"] else 0
        if "title" in changes:
            changes["title"] = require_text(
                changes["title"], "title", max_length=500, allow_empty=True
            )
        if "body" in changes:
            changes["body"] = require_text(
                changes["body"],
                "body",
                max_length=MAX_BODY,
                allow_empty=True,
                strip=False,
            )
        if "project_id" in changes:
            changes["project_id"] = optional_text(
                changes["project_id"], "project_id", max_length=64
            )
        note = self.storage.notes.update(
            note_id, expected_version=expected_version, actor=actor, **changes
        )
        self._publish("note.updated", {"note": asdict(note)})
        return note

    def update_merged(
        self,
        note_id: str,
        *,
        base_version: int,
        body: Any,
        expected_version: int | None = None,
        actor: str | None = None,
    ) -> Note:
        """Merge a writer's body into the current note when the edits do not overlap."""
        note = self.storage.notes.update_merged(
            note_id,
            base_version=base_version,
            body=require_text(body, "body", max_length=MAX_BODY, allow_empty=True, strip=False),
            expected_version=expected_version,
            actor=actor,
        )
        self._publish("note.updated", {"note": asdict(note)})
        return note

    def get(self, note_id: str) -> Note:
        """Return one note or raise ``NotFoundError``."""
        return self.storage.notes.require(note_id)

    def list(
        self, *, limit: int = 50, offset: int = 0, pinned: bool = False, trashed: bool = False
    ) -> list[Note]:
        """List notes, newest change first; ``pinned`` and ``trashed`` narrow the list."""
        if trashed:
            deleted = self.storage.notes.list(include_deleted=True)
            return [note for note in deleted if note.deleted_at][offset : offset + limit]
        items = self.storage.notes.list(limit=None, offset=0)
        if pinned:
            items = [note for note in items if note.pinned]
        return items[offset : offset + limit]

    def delete(self, note_id: str, *, actor: str | None = None) -> Note:
        """Soft-delete a note."""
        note = self.storage.notes.delete(note_id, actor=actor)
        self._publish("note.deleted", {"note": asdict(note)})
        return note

    def restore(self, note_id: str, *, actor: str | None = None) -> Note:
        """Bring a deleted note back."""
        note = self.storage.notes.restore(note_id, actor=actor)
        self._publish("note.restored", {"note": asdict(note)})
        return note

    def history(self, note_id: str) -> list[ChangeRecord]:
        """Return the change history of a note."""
        return self.storage.notes.history(note_id)
