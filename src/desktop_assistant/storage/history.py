"""Append-only change history.

Every mutation writes one row in the same transaction as the change itself, so a
record can never be updated without a matching history entry. Restoring an earlier
state is itself a new change: history is never rewritten.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.models import ChangeRecord

CHANGE_KINDS = ("create", "update", "delete", "restore")


def _dumps(value: dict[str, Any] | None) -> str | None:
    return None if value is None else json.dumps(value, sort_keys=True, default=str)


def _loads(value: str | None) -> dict[str, Any] | None:
    return None if value is None else json.loads(value)


def record_change(
    conn: sqlite3.Connection,
    *,
    entity_type: str,
    entity_id: str,
    version: int,
    kind: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    actor: str | None = None,
    run_id: str | None = None,
) -> None:
    """Write one history row; callers hold the transaction that made the change."""
    if kind not in CHANGE_KINDS:
        raise ValueError(f"unknown change kind {kind!r}")
    conn.execute(
        "INSERT INTO record_history "
        "(entity_type, entity_id, version, change_kind, changed_at, before_json, after_json, "
        " actor, run_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            entity_type,
            entity_id,
            version,
            kind,
            utc_now_iso(),
            _dumps(before),
            _dumps(after),
            actor,
            run_id,
        ),
    )


def history_for(conn: sqlite3.Connection, entity_type: str, entity_id: str) -> list[ChangeRecord]:
    """Return the change history of one record, oldest first."""
    rows = conn.execute(
        "SELECT * FROM record_history WHERE entity_type = ? AND entity_id = ? ORDER BY id",
        (entity_type, entity_id),
    )
    return [
        ChangeRecord(
            id=row["id"],
            entity_type=row["entity_type"],
            entity_id=row["entity_id"],
            version=row["version"],
            change_kind=row["change_kind"],
            changed_at=row["changed_at"],
            before=_loads(row["before_json"]),
            after=_loads(row["after_json"]),
            actor=row["actor"],
            run_id=row["run_id"],
        )
        for row in rows
    ]


def snapshot(
    conn: sqlite3.Connection, entity_type: str, entity_id: str, version: int
) -> dict[str, Any] | None:
    """Return the state a record had at ``version``, or ``None`` when it was deleted."""
    row = conn.execute(
        "SELECT after_json FROM record_history "
        "WHERE entity_type = ? AND entity_id = ? AND version = ? ORDER BY id DESC LIMIT 1",
        (entity_type, entity_id, version),
    ).fetchone()
    return None if row is None else _loads(row["after_json"])
