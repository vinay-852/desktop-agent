"""Immutable records stored by the assistant.

Every record carries ``version`` for optimistic concurrency, ``created_at`` and
``updated_at`` as ISO-8601 UTC strings, and ``deleted_at`` for soft deletion.
Timestamps are strings rather than datetimes so they sort in SQLite and match the
timestamps already written by the observability recorder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Project:
    """A container that groups tasks, events and notes."""

    id: str
    name: str
    description: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int


@dataclass(frozen=True, slots=True)
class Task:
    """A unit of work the assistant is tracking."""

    id: str
    title: str
    details: str
    status: str
    priority: int
    project_id: str | None
    due_at: str | None
    completed_at: str | None
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int


@dataclass(frozen=True, slots=True)
class Event:
    """A calendar entry."""

    id: str
    title: str
    starts_at: str
    ends_at: str | None
    location: str
    details: str
    project_id: str | None
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int
    series_id: str | None = None
    recurrence_rule: dict[str, Any] | None = None
    original_start: str | None = None
    cancelled: bool = False


@dataclass(frozen=True, slots=True)
class Note:
    """Free-form text the user asked the assistant to remember."""

    id: str
    title: str
    body: str
    project_id: str | None
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int
    pinned: bool = False


@dataclass(frozen=True, slots=True)
class Conversation:
    """A conversation thread; its messages are separate records."""

    id: str
    title: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int


@dataclass(frozen=True, slots=True)
class Message:
    """One turn inside a conversation."""

    id: str
    conversation_id: str
    role: str
    content: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    deleted_with: str | None
    version: int


@dataclass(frozen=True, slots=True)
class Workflow:
    """A named multi-step definition the assistant can run."""

    id: str
    name: str
    description: str
    definition: dict[str, Any]
    status: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int


@dataclass(frozen=True, slots=True)
class Memory:
    """A long-term fact the assistant may recall later."""

    id: str
    kind: str
    subject: str
    content: str
    source: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    version: int
    confidence: float = 0.7
    source_type: str = "user"
    source_ref: str = ""
    fingerprint: str = ""
    status: str = "active"
    last_confirmed_at: str | None = None
    supersedes_id: str | None = None


@dataclass(frozen=True, slots=True)
class ChangeRecord:
    """One entry in a record's append-only change history."""

    id: int
    entity_type: str
    entity_id: str
    version: int
    change_kind: str
    changed_at: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    actor: str | None
    run_id: str | None


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One full-text search result."""

    kind: str
    id: str
    title: str
    snippet: str
    rank: float
