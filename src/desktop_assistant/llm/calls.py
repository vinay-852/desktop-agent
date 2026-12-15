"""The record of every model call, including the failed and the abandoned ones.

One row per attempt, so a fallback shows as several rows for one answer. Costs are
stored per attempt, which is what makes the monthly total honest even when a provider
charged for a call that later timed out.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

MAX_TEXT = 20_000


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One attempt at calling a model."""

    id: int
    model: str
    provider: str
    status: str
    attempt: int
    error_kind: str | None
    error: str | None
    tokens_in: int
    tokens_out: int
    cost_usd: float
    duration_ms: float | None
    usage_estimated: bool
    conversation_id: str | None
    assistant: str
    created_at: str


class CallLog:
    """Write and read model call records."""

    def __init__(self, db: Database) -> None:
        """Bind the log to storage."""
        self._db = db

    def record(
        self,
        *,
        model: str,
        provider: str,
        status: str,
        attempt: int = 1,
        error_kind: str | None = None,
        error: str | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        duration_ms: float | None = None,
        usage_estimated: bool = False,
        conversation_id: str | None = None,
        assistant: str = "",
        request_text: str | None = None,
        response_text: str | None = None,
        run_id: str | None = None,
    ) -> int:
        """Append one attempt and return its row id."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO llm_calls (run_id, conversation_id, assistant, model, provider, "
                "attempt, status, error_kind, error, tokens_in, tokens_out, cost_usd, "
                "duration_ms, usage_estimated, request_text, response_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    conversation_id,
                    assistant,
                    model,
                    provider,
                    attempt,
                    status,
                    error_kind,
                    (error or "")[:500] or None,
                    int(tokens_in),
                    int(tokens_out),
                    float(cost_usd),
                    duration_ms,
                    1 if usage_estimated else 0,
                    (request_text or "")[:MAX_TEXT] or None,
                    (response_text or "")[:MAX_TEXT] or None,
                    utc_now_iso(),
                ),
            )
        return int(cursor.lastrowid or 0)

    def list(
        self,
        *,
        limit: int = 50,
        model: str | None = None,
        status: str | None = None,
        conversation_id: str | None = None,
    ) -> list[CallRecord]:
        """List recent calls, newest first."""
        clauses: list[str] = []
        params: list[Any] = []
        for field, value in (
            ("model", model),
            ("status", status),
            ("conversation_id", conversation_id),
        ):
            if value is not None:
                clauses.append(f"{field} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = (
            self._db.connection()
            .execute(
                f"SELECT * FROM llm_calls {where} ORDER BY id DESC LIMIT ?",
                (*params, limit),
            )
            .fetchall()
        )
        return [self._record(row) for row in rows]

    def totals(self, *, since: str | None = None, until: str | None = None) -> dict[str, Any]:
        """Return counts, tokens and cost, overall and per model."""
        clauses: list[str] = []
        params: list[Any] = []
        if since:
            clauses.append("created_at >= ?")
            params.append(since)
        if until:
            clauses.append("created_at < ?")
            params.append(until)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        overall = (
            self._db.connection()
            .execute(
                "SELECT COUNT(*) AS calls, "
                "SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed, "
                "COALESCE(SUM(tokens_in), 0) AS tokens_in, "
                "COALESCE(SUM(tokens_out), 0) AS tokens_out, "
                "COALESCE(SUM(cost_usd), 0) AS cost_usd "
                f"FROM llm_calls {where}",
                params,
            )
            .fetchone()
        )
        by_model = (
            self._db.connection()
            .execute(
                "SELECT model, COUNT(*) AS calls, COALESCE(SUM(cost_usd), 0) AS cost_usd "
                f"FROM llm_calls {where} GROUP BY model ORDER BY cost_usd DESC",
                params,
            )
            .fetchall()
        )
        return {
            "calls": int(overall["calls"] or 0),
            "failed": int(overall["failed"] or 0),
            "tokens_in": int(overall["tokens_in"] or 0),
            "tokens_out": int(overall["tokens_out"] or 0),
            "cost_usd": round(float(overall["cost_usd"] or 0.0), 8),
            "by_model": [
                {
                    "model": row["model"],
                    "calls": int(row["calls"]),
                    "cost_usd": round(float(row["cost_usd"]), 8),
                }
                for row in by_model
            ],
        }

    @staticmethod
    def _record(row: Any) -> CallRecord:
        return CallRecord(
            id=row["id"],
            model=row["model"],
            provider=row["provider"],
            status=row["status"],
            attempt=row["attempt"],
            error_kind=row["error_kind"],
            error=row["error"],
            tokens_in=row["tokens_in"],
            tokens_out=row["tokens_out"],
            cost_usd=row["cost_usd"],
            duration_ms=row["duration_ms"],
            usage_estimated=bool(row["usage_estimated"]),
            conversation_id=row["conversation_id"],
            assistant=row["assistant"],
            created_at=row["created_at"],
        )
