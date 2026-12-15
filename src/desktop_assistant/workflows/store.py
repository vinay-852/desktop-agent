"""Durable workflow runs and their step journal.

A run is a row; every node appends a step with the state it produced. That journal is
what makes a run inspectable, replayable and branchable even though the graph engine
keeps its own checkpoints.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

RUN_STATUSES = ("queued", "running", "paused", "succeeded", "failed", "cancelled")


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    """One multi-step run."""

    id: str
    kind: str
    thread_id: str
    status: str
    input: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    partial: bool
    parent_id: str | None
    branch_of_step: int | None
    pause_requested: bool
    created_at: str
    updated_at: str
    finished_at: str | None


class WorkflowStore:
    """Create, update and inspect workflow runs and steps."""

    def __init__(self, db: Database) -> None:
        """Bind the store to storage."""
        self._db = db

    def create(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        parent_id: str | None = None,
        branch_of_step: int | None = None,
    ) -> WorkflowRun:
        """Create a queued run."""
        run_id = f"run_{uuid4().hex[:16]}"
        now = utc_now_iso()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO workflow_runs (id, kind, thread_id, status, input, parent_id, "
                "branch_of_step, created_at, updated_at) "
                "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?)",
                (
                    run_id,
                    kind,
                    run_id,
                    json.dumps(payload, sort_keys=True),
                    parent_id,
                    branch_of_step,
                    now,
                    now,
                ),
            )
        return self.require(run_id)

    def get(self, run_id: str) -> WorkflowRun | None:
        """Return one run or ``None``."""
        row = (
            self._db.connection()
            .execute("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
            .fetchone()
        )
        return None if row is None else self._run(row)

    def require(self, run_id: str) -> WorkflowRun:
        """Return one run or raise ``KeyError``."""
        run = self.get(run_id)
        if run is None:
            raise KeyError(run_id)
        return run

    def list(
        self, *, kind: str | None = None, status: str | None = None, limit: int = 50
    ) -> list[WorkflowRun]:
        """List runs, newest first."""
        clauses: list[str] = []
        params: list[Any] = []
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = (
            self._db.connection()
            .execute(
                f"SELECT * FROM workflow_runs {where} ORDER BY created_at DESC LIMIT ?",
                (*params, limit),
            )
            .fetchall()
        )
        return [self._run(row) for row in rows]

    def mark_running(self, run_id: str) -> WorkflowRun:
        """Mark a run as executing."""
        return self._update(run_id, status="running")

    def finish(
        self,
        run_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        partial: bool = False,
    ) -> WorkflowRun:
        """Close a run with its result or error."""
        return self._update(
            run_id,
            status=status,
            result=json.dumps(result, sort_keys=True, default=str) if result else None,
            error=error,
            partial=1 if partial else 0,
            finished_at=utc_now_iso(),
        )

    def request_pause(self, run_id: str) -> WorkflowRun:
        """Ask a running workflow to stop at the next node boundary."""
        return self._update(run_id, pause_requested=1)

    def clear_pause(self, run_id: str) -> WorkflowRun:
        """Clear a pause request."""
        return self._update(run_id, pause_requested=0)

    def append_step(
        self,
        run_id: str,
        node: str,
        state: dict[str, Any],
        *,
        status: str = "ok",
        error: str | None = None,
    ) -> int:
        """Record one node's state in the run journal."""
        with self._db.transaction() as conn:
            seq = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM workflow_steps WHERE run_id = ?",
                (run_id,),
            ).fetchone()[0]
            cursor = conn.execute(
                "INSERT INTO workflow_steps (run_id, seq, node, state, status, error, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    int(seq),
                    node,
                    json.dumps(state, sort_keys=True, default=str),
                    status,
                    error,
                    utc_now_iso(),
                ),
            )
        return int(cursor.lastrowid or 0)

    def steps(self, run_id: str) -> list[dict[str, Any]]:
        """Return a run's journal."""
        rows = (
            self._db.connection()
            .execute("SELECT * FROM workflow_steps WHERE run_id = ? ORDER BY seq", (run_id,))
            .fetchall()
        )
        return [
            {
                "id": row["id"],
                "seq": row["seq"],
                "node": row["node"],
                "status": row["status"],
                "error": row["error"],
                "created_at": row["created_at"],
                "state": json.loads(row["state"]),
            }
            for row in rows
        ]

    def is_pause_requested(self, run_id: str) -> bool:
        """Return whether a pause has been asked for."""
        row = (
            self._db.connection()
            .execute("SELECT pause_requested FROM workflow_runs WHERE id = ?", (run_id,))
            .fetchone()
        )
        return bool(row and row["pause_requested"])

    def counts(self) -> dict[str, int]:
        """Return run counts per status."""
        rows = (
            self._db.connection()
            .execute("SELECT status, COUNT(*) AS count FROM workflow_runs GROUP BY status")
            .fetchall()
        )
        return {row["status"]: int(row["count"]) for row in rows}

    def _update(self, run_id: str, **fields: Any) -> WorkflowRun:
        assignments = ", ".join(f"{name} = ?" for name in fields)
        with self._db.transaction() as conn:
            conn.execute(
                f"UPDATE workflow_runs SET {assignments}, updated_at = ? WHERE id = ?",
                (*fields.values(), utc_now_iso(), run_id),
            )
        return self.require(run_id)

    @staticmethod
    def _run(row: Any) -> WorkflowRun:
        return WorkflowRun(
            id=row["id"],
            kind=row["kind"],
            thread_id=row["thread_id"],
            status=row["status"],
            input=json.loads(row["input"]),
            result=json.loads(row["result"]) if row["result"] else None,
            error=row["error"],
            partial=bool(row["partial"]),
            parent_id=row["parent_id"],
            branch_of_step=row["branch_of_step"],
            pause_requested=bool(row["pause_requested"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            finished_at=row["finished_at"],
        )
