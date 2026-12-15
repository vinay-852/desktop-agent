"""The service layer: one place for the assistant's application rules.

Callers - the local API, the CLI, and later the agent loop - use these objects and
never touch SQL or HTTP. Opening the facade also opens storage and applies migrations.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from desktop_assistant.config import Settings
from desktop_assistant.services.calendar import CalendarService
from desktop_assistant.services.conversations import ConversationService
from desktop_assistant.services.files import FileService
from desktop_assistant.services.hooks import EventBus
from desktop_assistant.services.memories import MemoryService
from desktop_assistant.services.notes import NoteService
from desktop_assistant.services.tasks import TaskService
from desktop_assistant.storage import Storage
from desktop_assistant.storage.models import ChangeRecord, SearchHit


class Services:
    """All application services, sharing one database and one event bus."""

    def __init__(self, storage: Storage, settings: Settings) -> None:
        """Build the services over an open database."""
        self.storage = storage
        self.bus = EventBus(settings.hook_urls)
        self.tasks = TaskService(storage, self.bus)
        self.notes = NoteService(storage, self.bus)
        self.calendar = CalendarService(storage, self.bus)
        self.conversations = ConversationService(storage, self.bus)
        self.memories = MemoryService(storage, self.bus, settings)
        self.files = FileService(settings.workspaces)
        # Set by Runtime once the gateway exists; keeps the job handler independent.
        self.knowledge: Any = None
        self.workflows: Any = None
        self.policy: Any = None
        self.approvals: Any = None
        self.audit: Any = None
        self.alerts: Any = None
        self.monitor: Any = None
        self.pii: Any = None
        self.data: Any = None
        self.spend_today: Any = None

    @classmethod
    def open(cls, data_dir: Path, settings: Settings) -> Services:
        """Open storage (migrating it) and build the services."""
        return cls(Storage.open(data_dir), settings)

    def search(
        self, query: str, *, kinds: list[str] | None = None, limit: int = 20
    ) -> list[SearchHit]:
        """Search notes, tasks and messages."""
        return self.storage.search(query, kinds=kinds, limit=limit)

    def history(self, entity_type: str, entity_id: str) -> list[ChangeRecord]:
        """Return the change history of any record kind."""
        return self.storage.history(entity_type, entity_id)

    def close(self) -> None:
        """Stop hook delivery and close the database."""
        self.bus.close()
        self.storage.close()

    def __enter__(self) -> Services:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


__all__ = [
    "CalendarService",
    "ConversationService",
    "EventBus",
    "FileService",
    "MemoryService",
    "NoteService",
    "Services",
    "TaskService",
]
