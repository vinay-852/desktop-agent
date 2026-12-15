"""Long-term memory: facts the user asked the assistant to remember."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from desktop_assistant.services.base import Service, require_text
from desktop_assistant.storage.models import Memory


class MemoryService(Service):
    """Remember, recall and forget small facts."""

    def remember(
        self,
        *,
        content: Any,
        kind: str = "fact",
        subject: str = "",
        source: str = "",
        actor: str | None = None,
    ) -> Memory:
        """Store one memory."""
        memory = self.storage.memories.create(
            actor=actor,
            kind=require_text(kind, "kind", max_length=50),
            subject=require_text(subject, "subject", max_length=200, allow_empty=True),
            content=require_text(content, "content", max_length=20_000, strip=False),
            source=require_text(source, "source", max_length=200, allow_empty=True),
        )
        self._publish("memory.remembered", {"memory": asdict(memory)})
        return memory

    def recall(
        self, query: str | None = None, *, kind: str | None = None, limit: int = 20
    ) -> list[Memory]:
        """Return memories matching a query, newest first."""
        filters = {"kind": kind} if kind else {}
        memories = self.storage.memories.list(limit=max(limit * 4, 50), **filters)
        if query:
            needle = query.lower()
            memories = [
                memory
                for memory in memories
                if needle in memory.content.lower() or needle in memory.subject.lower()
            ]
        return memories[:limit]

    def list(self, *, limit: int = 50) -> list[Memory]:
        """List recent memories."""
        return self.storage.memories.list(limit=limit)

    def forget(self, memory_id: str, *, actor: str | None = None) -> Memory:
        """Soft-delete a memory."""
        memory = self.storage.memories.delete(memory_id, actor=actor)
        self._publish("memory.forgotten", {"memory": asdict(memory)})
        return memory
