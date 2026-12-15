"""Long-term memory with provenance, confidence, conflict handling and cleanup.

A fact is only useful if the user can ask why the assistant believes it. Every memory
keeps where it came from, how sure the assistant is, when it was last confirmed, and
any conflict with another memory. Cleanup merges duplicates, archives stale low-
confidence facts, and never silently deletes something the user asked to keep.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.base import Service, require_text
from desktop_assistant.storage.models import Memory

CONFLICT_PROMPT = (
    "You compare a new fact with facts already remembered. Do they contradict each "
    "other? Answer with JSON only: "
    '{"conflicts": [{"memory_id": "<id>", "explanation": "<one sentence>"}]}. '
    "An update that replaces an old value is a conflict; extra detail is not."
)


def fingerprint(text: str) -> str:
    """Return a stable fingerprint for near-identical facts."""
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    normalized = re.sub(r"[^\w ]", "", normalized)
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


class MemoryService(Service):
    """Remember, recall, explain, reconcile and forget facts."""

    def __init__(self, storage, bus, settings=None) -> None:
        """Bind the service and remember the settings used by cleanup."""
        super().__init__(storage, bus)
        self._settings = settings

    def remember(
        self,
        *,
        content: Any,
        kind: str = "fact",
        subject: str = "",
        source: str = "",
        source_type: str = "user",
        source_ref: str = "",
        confidence: float = 0.7,
        actor: str | None = None,
    ) -> Memory:
        """Store one fact, confirming an identical one instead of duplicating it."""
        text = require_text(content, "content", max_length=20_000, strip=False)
        value = max(0.0, min(1.0, float(confidence)))
        fp = fingerprint(text)
        existing = [
            memory
            for memory in self.storage.memories.list(limit=500)
            if memory.fingerprint == fp and memory.status == "active"
        ]
        if existing:
            confirmed = self.storage.memories.update(
                existing[0].id,
                confidence=max(existing[0].confidence, value),
                last_confirmed_at=utc_now_iso(),
            )
            self._publish("memory.confirmed", {"memory": asdict(confirmed)})
            return confirmed
        memory = self.storage.memories.create(
            actor=actor,
            kind=require_text(kind, "kind", max_length=50),
            subject=require_text(subject, "subject", max_length=200, allow_empty=True),
            content=text,
            source=require_text(source, "source", max_length=200, allow_empty=True),
            source_type=require_text(source_type, "source_type", max_length=50, allow_empty=True),
            source_ref=require_text(source_ref, "source_ref", max_length=500, allow_empty=True),
            confidence=value,
            fingerprint=fp,
            status="active",
            last_confirmed_at=utc_now_iso(),
        )
        self._publish("memory.remembered", {"memory": asdict(memory)})
        return memory

    def recall(
        self, query: str | None = None, *, kind: str | None = None, limit: int = 20
    ) -> list[Memory]:
        """Return active memories matching a query, newest first."""
        filters = {"kind": kind, "status": "active"} if kind else {"status": "active"}
        memories = self.storage.memories.list(limit=max(limit * 4, 50), **filters)
        if query:
            needle = query.lower()
            memories = [
                memory
                for memory in memories
                if needle in memory.content.lower() or needle in memory.subject.lower()
            ]
        return memories[:limit]

    def list(self, *, limit: int = 100, include_archived: bool = False) -> list[Memory]:
        """List memories, optionally including archived ones."""
        filters = {} if include_archived else {"status": "active"}
        return self.storage.memories.list(limit=limit, **filters)

    def require(self, memory_id: str) -> Memory:
        """Return one memory or raise ``NotFoundError``."""
        return self.storage.memories.require(memory_id)

    def explain(self, memory_id: str) -> dict[str, Any]:
        """Explain where a fact came from, how sure the assistant is and any conflict."""
        memory = self.storage.memories.require(memory_id)
        history = [
            {
                "version": entry.version,
                "kind": entry.change_kind,
                "at": entry.changed_at,
                "actor": entry.actor,
            }
            for entry in self.storage.memories.history(memory_id)
        ]
        conflicts = [
            conflict
            for conflict in self.conflicts()
            if memory_id in (conflict["memory_a"], conflict["memory_b"])
        ]
        return {
            "memory": asdict(memory),
            "provenance": {
                "source_type": memory.source_type,
                "source_ref": memory.source_ref,
                "confidence": memory.confidence,
                "created_at": memory.created_at,
                "last_confirmed_at": memory.last_confirmed_at,
                "history": history,
            },
            "conflicts": conflicts,
        }

    def set_confidence(self, memory_id: str, confidence: float) -> Memory:
        """Change how sure the assistant is about a fact."""
        value = max(0.0, min(1.0, float(confidence)))
        return self.storage.memories.update(memory_id, confidence=value)

    def archive(self, memory_id: str, *, actor: str | None = None) -> Memory:
        """Stop using a fact without deleting it."""
        return self.storage.memories.update(memory_id, status="archived", actor=actor)

    def restore(self, memory_id: str) -> Memory:
        """Bring an archived fact back."""
        return self.storage.memories.update(memory_id, status="active")

    def forget(self, memory_id: str, *, actor: str | None = None) -> Memory:
        """Delete a fact the user does not want kept."""
        memory = self.storage.memories.delete(memory_id, actor=actor)
        self._publish("memory.forgotten", {"memory": asdict(memory)})
        return memory

    def forget_subject(self, subject: str) -> int:
        """Forget every active fact about one subject."""
        matches = [
            memory
            for memory in self.recall(subject=subject)
            if memory.subject.lower() == subject.lower()
        ]
        for memory in matches:
            self.forget(memory.id)
        return len(matches)

    def conflicts(self, status: str = "open") -> list[dict[str, Any]]:
        """List memory conflicts, newest first."""
        rows = (
            self.storage.db.connection()
            .execute(
                "SELECT * FROM memory_conflicts WHERE status = ? ORDER BY id DESC",
                (status,),
            )
            .fetchall()
        )
        return [dict(row) for row in rows]

    def record_conflict(self, memory_a: str, memory_b: str, explanation: str) -> int:
        """Record a disagreement between two facts."""
        with self.storage.db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO memory_conflicts (memory_a, memory_b, explanation, created_at) "
                "VALUES (?, ?, ?, ?)",
                (memory_a, memory_b, explanation[:1000], utc_now_iso()),
            )
        self._publish(
            "memory.conflict",
            {"memory_a": memory_a, "memory_b": memory_b, "explanation": explanation},
        )
        return int(cursor.lastrowid or 0)

    def resolve_conflict(self, conflict_id: int) -> bool:
        """Mark a conflict as resolved (the user decided)."""
        with self.storage.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE memory_conflicts SET status = 'resolved' WHERE id = ?",
                (conflict_id,),
            )
        return cursor.rowcount > 0

    def detect_conflicts(
        self, memory: Memory, gateway: Any, *, model: str | None = None
    ) -> list[dict[str, Any]]:
        """Ask the model whether a new fact disagrees with related active facts."""
        related = [
            other
            for other in self.recall(limit=10)
            if other.id != memory.id
            and (other.subject.lower() == memory.subject.lower() or other.kind == memory.kind)
        ][:6]
        if not related:
            return []
        listing = "\n".join(f"- id={other.id}: {other.content}" for other in related)
        completion = gateway.chat(
            [
                SystemMessage(content=CONFLICT_PROMPT),
                HumanMessage(content=f"New fact: {memory.content}\n\nExisting facts:\n{listing}"),
            ],
            model=model,
            assistant="memory",
        )
        parsed = self._parse(completion.text)
        found: list[dict[str, Any]] = []
        for item in (parsed or {}).get("conflicts", []):
            other_id = str(item.get("memory_id", ""))
            explanation = str(item.get("explanation", "the facts disagree"))
            if other_id and other_id != memory.id:
                self.record_conflict(memory.id, other_id, explanation)
                found.append({"memory_b": other_id, "explanation": explanation})
        return found

    def cleanup(self, *, now: datetime | None = None) -> dict[str, int]:
        """Merge duplicates and archive stale, low-confidence facts."""
        moment = now or datetime.now(UTC)
        cutoff = (moment - timedelta(days=self._stale_days())).isoformat().replace("+00:00", "Z")
        merged = 0
        archived = 0
        active = self.list(limit=1000)
        by_fingerprint: dict[str, list[Memory]] = {}
        for memory in active:
            by_fingerprint.setdefault(memory.fingerprint or fingerprint(memory.content), []).append(
                memory
            )
        for group in by_fingerprint.values():
            if len(group) < 2:
                continue
            group.sort(key=lambda item: (item.confidence, item.updated_at), reverse=True)
            keeper = group[0]
            for duplicate in group[1:]:
                self.storage.memories.update(
                    duplicate.id, status="archived", supersedes_id=keeper.id
                )
                merged += 1
        for memory in self.list(limit=1000):
            if (
                memory.confidence < self._min_confidence()
                and (memory.last_confirmed_at or memory.created_at) < cutoff
            ):
                self.storage.memories.update(memory.id, status="archived")
                archived += 1
        return {"merged": merged, "archived": archived}

    def _stale_days(self) -> int:
        settings = getattr(self, "_settings", None)
        return int(getattr(settings, "memory_stale_days", 180)) if settings else 180

    def _min_confidence(self) -> float:
        settings = getattr(self, "_settings", None)
        return float(getattr(settings, "memory_min_confidence", 0.4)) if settings else 0.4

    @staticmethod
    def _parse(text: str) -> dict[str, Any] | None:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None


__all__ = ["MemoryService", "fingerprint"]
