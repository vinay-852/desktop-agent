"""An append-only, hash-chained record of what the system did and why.

Each entry hashes the previous hash and its own canonical payload, so editing or
removing a row breaks verification. The table is never updated by application code.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database


def _digest(prev_hash: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{prev_hash}\n{canonical}".encode()).hexdigest()


class AuditLog:
    """Append entries and verify the chain."""

    def __init__(self, db: Database) -> None:
        """Bind the log to storage."""
        self._db = db
        self._lock = threading.Lock()

    def append(
        self,
        *,
        actor: str,
        action: str,
        target: str = "",
        outcome: str = "ok",
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append one entry and return it."""
        with self._lock, self._db.transaction() as conn:
            row = conn.execute(
                "SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq = int(row["seq"]) + 1 if row else 1
            prev_hash = row["hash"] if row else ""
            at = utc_now_iso()
            payload = {
                "seq": seq,
                "at": at,
                "actor": actor,
                "action": action,
                "target": target,
                "outcome": outcome,
                "detail": detail or {},
            }
            digest = _digest(prev_hash, payload)
            conn.execute(
                "INSERT INTO audit_log (seq, at, actor, action, target, outcome, detail, "
                "prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    seq,
                    at,
                    actor,
                    action,
                    target,
                    outcome,
                    json.dumps(detail or {}, sort_keys=True, default=str),
                    prev_hash,
                    digest,
                ),
            )
        return {**payload, "prev_hash": prev_hash, "hash": digest}

    def entries(self, limit: int = 100, action: str | None = None) -> list[dict[str, Any]]:
        """Return the most recent entries, newest first."""
        clause = "WHERE action = ?" if action else ""
        params: tuple[Any, ...] = (action, limit) if action else (limit,)
        rows = (
            self._db.connection()
            .execute(f"SELECT * FROM audit_log {clause} ORDER BY seq DESC LIMIT ?", params)
            .fetchall()
        )
        return [
            {
                "seq": row["seq"],
                "at": row["at"],
                "actor": row["actor"],
                "action": row["action"],
                "target": row["target"],
                "outcome": row["outcome"],
                "detail": json.loads(row["detail"]),
                "hash": row["hash"],
            }
            for row in rows
        ]

    def verify(self) -> dict[str, Any]:
        """Recompute the chain and report the first broken entry."""
        rows = self._db.connection().execute("SELECT * FROM audit_log ORDER BY seq").fetchall()
        prev_hash = ""
        for index, row in enumerate(rows, start=1):
            if int(row["seq"]) != index:
                return {
                    "valid": False,
                    "entries": len(rows),
                    "broken_at": index,
                    "reason": "a sequence number is missing",
                }
            payload = {
                "seq": row["seq"],
                "at": row["at"],
                "actor": row["actor"],
                "action": row["action"],
                "target": row["target"],
                "outcome": row["outcome"],
                "detail": json.loads(row["detail"]),
            }
            if _digest(prev_hash, payload) != row["hash"]:
                return {
                    "valid": False,
                    "entries": len(rows),
                    "broken_at": index,
                    "reason": "the entry hash does not match its content",
                }
            prev_hash = row["hash"]
        return {"valid": True, "entries": len(rows), "broken_at": None}
