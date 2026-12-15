"""Exception hierarchy shared by the assistant."""

from __future__ import annotations

from collections.abc import Sequence


class AssistantError(Exception):
    """Base class for every error raised by the assistant."""


class ConfigError(AssistantError):
    """A configuration problem, possibly several problems reported together."""

    def __init__(self, problems: Sequence[str]) -> None:
        """Store every problem so callers can report them all at once."""
        self.problems: list[str] = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))

    def __str__(self) -> str:
        """Return the problems as one semicolon separated line."""
        return "; ".join(self.problems)


class MissingSecretError(AssistantError):
    """A secret required for the requested operation has not been configured."""


class StorageError(AssistantError):
    """A storage operation failed."""


class NotFoundError(StorageError):
    """The requested record does not exist."""

    def __init__(self, entity: str, entity_id: str) -> None:
        """Name the entity and id that could not be found."""
        self.entity = entity
        self.entity_id = entity_id
        super().__init__(f"{entity} {entity_id!r} does not exist")


class ConflictError(StorageError):
    """A record changed after the caller read it, so the write was refused."""

    def __init__(self, entity: str, entity_id: str, expected: int, actual: int) -> None:
        """Report the version the caller expected and the one now stored."""
        self.entity = entity
        self.entity_id = entity_id
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"{entity} {entity_id!r} is at version {actual}, not {expected}: "
            "reload the record and reapply the change"
        )


class MergeConflictError(StorageError):
    """Two writers changed overlapping text, so no automatic merge was possible."""

    def __init__(self, entity: str, entity_id: str, merged_text: str, conflicts: int) -> None:
        """Carry the text with conflict markers so the caller can resolve it."""
        self.entity = entity
        self.entity_id = entity_id
        self.merged_text = merged_text
        self.conflicts = conflicts
        super().__init__(
            f"{entity} {entity_id!r} has {conflicts} conflicting change(s); "
            "resolve the marked regions and write again"
        )


class SchemaError(StorageError):
    """The database schema is missing, ahead of the code, or was altered by hand."""


class ValidationError(AssistantError):
    """A caller supplied a value the application rules do not accept."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        """Keep the offending field name when there is one."""
        self.field = field
        super().__init__(f"{field}: {message}" if field else message)


class AccessError(AssistantError):
    """An operation tried to leave the folder the user allowed."""


class WorkspaceNotFoundError(NotFoundError):
    """The named workspace is not one the user configured."""

    def __init__(self, name: str) -> None:
        """Name the workspace that is not configured."""
        self.entity = "workspace"
        self.entity_id = name
        AssistantError.__init__(self, f"workspace {name!r} is not configured")
