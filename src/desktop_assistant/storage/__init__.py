"""Local storage facade.

The rest of the system talks to :class:`Storage` and record objects; SQL, migrations
and connection handling stay in this package. Opening storage creates the data
directory, applies pending migrations and returns a ready-to-use object.
"""

from __future__ import annotations

from pathlib import Path

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.paths import ensure_data_dir
from desktop_assistant.storage.database import Database, MigrationStatus
from desktop_assistant.storage.history import history_for
from desktop_assistant.storage.migrations import MIGRATIONS, Migration
from desktop_assistant.storage.models import ChangeRecord, SearchHit
from desktop_assistant.storage.repository import (
    ConversationRepository,
    EventRepository,
    MemoryRepository,
    MessageRepository,
    NoteRepository,
    ProjectRepository,
    Repository,
    TaskRepository,
    WorkflowRepository,
)
from desktop_assistant.storage.retention import RetentionAction, RetentionPolicy
from desktop_assistant.storage.search import search as run_search

DATABASE_NAME = "assistant.db"


class Storage:
    """One local database with a repository per record kind."""

    def __init__(self, db: Database) -> None:
        """Wrap an existing database handle."""
        self.db = db
        self.projects = ProjectRepository(db)
        self.tasks = TaskRepository(db)
        self.events = EventRepository(db)
        self.notes = NoteRepository(db)
        self.conversations = ConversationRepository(db)
        self.messages = MessageRepository(db)
        self.workflows = WorkflowRepository(db)
        self.memories = MemoryRepository(db)
        self._repositories: dict[str, Repository] = {
            repository.entity_type: repository
            for repository in (
                self.projects,
                self.tasks,
                self.events,
                self.notes,
                self.conversations,
                self.messages,
                self.workflows,
                self.memories,
            )
        }

    @classmethod
    def open(cls, data_dir: Path, *, migrate: bool = True) -> Storage:
        """Create the data directory if needed and open (and migrate) the database."""
        ensure_data_dir(data_dir)
        storage = cls(Database(Path(data_dir) / DATABASE_NAME))
        if migrate:
            storage.migrate()
        return storage

    def repository(self, entity_type: str) -> Repository:
        """Return the repository for an entity type, for generic callers."""
        try:
            return self._repositories[entity_type]
        except KeyError:
            raise ValueError(f"unknown entity type {entity_type!r}") from None

    def search(
        self, query: str, *, kinds: list[str] | None = None, limit: int = 20
    ) -> list[SearchHit]:
        """Search notes, tasks and messages in one call."""
        return run_search(self.db, query, kinds=kinds, limit=limit)

    def history(self, entity_type: str, entity_id: str) -> list[ChangeRecord]:
        """Return the change history of any record kind."""
        self.repository(entity_type)
        return history_for(self.db.connection(), entity_type, entity_id)

    def restore_version(
        self, entity_type: str, entity_id: str, version: int, *, actor: str | None = None
    ) -> object:
        """Reapply an earlier state of any record kind as a new version."""
        return self.repository(entity_type).restore_version(entity_id, version, actor=actor)

    def migrate(self, target: int | None = None) -> list[Migration]:
        """Apply pending migrations, returning the ones that ran."""
        return self.db.migrate(target)

    def downgrade(self, target: int) -> list[Migration]:
        """Reverse migrations above ``target``, returning the ones undone."""
        return self.db.downgrade(target)

    def schema_status(self) -> list[MigrationStatus]:
        """Return the applied and pending schema versions."""
        return self.db.status()

    def retention_plan(self, policy: RetentionPolicy) -> list[RetentionAction]:
        """Describe what the retention policy would erase."""
        return policy.actions(self.db, self.db.path.parent)

    def apply_retention(self, policy: RetentionPolicy) -> list[RetentionAction]:
        """Erase everything the retention policy covers."""
        return policy.apply(self.db, self.db.path.parent)

    def close(self) -> None:
        """Close every connection this storage opened."""
        self.db.close()

    def __enter__(self) -> Storage:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


__all__ = [
    "DATABASE_NAME",
    "MIGRATIONS",
    "Database",
    "RetentionAction",
    "RetentionPolicy",
    "Storage",
    "utc_now_iso",
]
