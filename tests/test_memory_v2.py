"""Long-term memory: provenance, dedupe, conflicts, cleanup and user control."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from desktop_assistant.runtime import Runtime
from support.fakes import ScriptedGateway


def test_remember_keeps_provenance_and_explains(runtime: Runtime) -> None:
    memory = runtime.services.memories.remember(
        content="Prefers short answers",
        kind="preference",
        subject="style",
        source_type="conversation",
        source_ref="conv_123",
        confidence=0.8,
    )
    explained = runtime.services.memories.explain(memory.id)
    assert explained["provenance"]["source_type"] == "conversation"
    assert explained["provenance"]["source_ref"] == "conv_123"
    assert explained["provenance"]["confidence"] == 0.8
    assert explained["provenance"]["history"][0]["kind"] == "create"


def test_identical_fact_is_confirmed_not_duplicated(runtime: Runtime) -> None:
    first = runtime.services.memories.remember(content="Likes tea", confidence=0.5)
    second = runtime.services.memories.remember(content="likes tea", confidence=0.9)
    assert first.id == second.id
    assert second.confidence == 0.9
    assert len(runtime.services.memories.list()) == 1


def test_conflicts_are_detected_and_resolvable(runtime: Runtime) -> None:
    existing = runtime.services.memories.remember(
        content="The deadline is 12 May", subject="deadline", kind="fact"
    )

    def router(system: str, human: str) -> str:
        match = re.search(r"id=(mem_[a-z0-9]+)", human)
        other = match.group(1) if match else existing.id
        return json.dumps(
            {"conflicts": [{"memory_id": other, "explanation": "different deadlines"}]}
        )

    fresh = runtime.services.memories.remember(
        content="The deadline is 30 June", subject="deadline", kind="fact"
    )
    found = runtime.services.memories.detect_conflicts(fresh, ScriptedGateway(router))
    assert found
    conflicts = runtime.services.memories.conflicts()
    assert conflicts and conflicts[0]["status"] == "open"
    assert runtime.services.memories.resolve_conflict(conflicts[0]["id"]) is True
    assert runtime.services.memories.conflicts() == []


def test_cleanup_merges_duplicates_and_archives_stale(runtime: Runtime) -> None:
    first = runtime.services.memories.remember(content="Duplicate fact", confidence=0.9)
    second = runtime.services.storage.memories.create(
        kind="fact",
        content="Duplicate fact",
        confidence=0.5,
        fingerprint=first.fingerprint,
        status="active",
    )
    stale = runtime.services.memories.remember(content="Old weak fact", confidence=0.1)
    old = (datetime.now(UTC) - timedelta(days=400)).isoformat().replace("+00:00", "Z")
    runtime.services.storage.db.connection().execute(
        "UPDATE memories SET created_at = ?, last_confirmed_at = ? WHERE id = ?",
        (old, old, stale.id),
    )
    result = runtime.services.memories.cleanup()
    assert result["merged"] == 1
    assert result["archived"] >= 1
    active = {memory.id for memory in runtime.services.memories.list()}
    assert first.id in active and second.id not in active
    assert stale.id not in active


def test_user_can_archive_restore_and_forget(runtime: Runtime) -> None:
    memory = runtime.services.memories.remember(content="Out of date preference")
    archived = runtime.services.memories.archive(memory.id)
    assert archived.status == "archived"
    assert runtime.services.memories.list() == []
    restored = runtime.services.memories.restore(memory.id)
    assert restored.status == "active"
    runtime.services.memories.set_confidence(memory.id, 0.2)
    assert runtime.services.memories.list()[0].confidence == 0.2
    runtime.services.memories.forget(memory.id)
    assert runtime.services.memories.list() == []
