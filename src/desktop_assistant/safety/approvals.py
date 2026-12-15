"""Human-in-the-loop approvals for actions the policy flags.

A pending approval survives restarts because it is a row. Approving executes the tool
through the same service layer the assistant would have used; rejecting leaves the
world untouched. Both are audited.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from desktop_assistant.assistants import tools as tool_registry
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.safety.audit import AuditLog
from desktop_assistant.storage.database import Database


@dataclass(frozen=True, slots=True)
class Approval:
    """One action waiting for, or decided by, the user."""

    id: str
    assistant: str
    action: str
    args: dict[str, Any]
    reason: str
    status: str
    conversation_id: str | None
    result: dict[str, Any] | None
    created_at: str
    decided_at: str | None


class ApprovalService:
    """Create, list, approve and reject pending actions."""

    def __init__(self, db: Database, services: Any, audit: AuditLog) -> None:
        """Bind the service to storage, the tools and the audit log."""
        self._db = db
        self._services = services
        self._audit = audit

    def create(
        self,
        *,
        assistant: str,
        action: str,
        args: dict[str, Any] | None,
        reason: str,
        conversation_id: str | None = None,
    ) -> Approval:
        """Record an action that needs the user's approval."""
        approval_id = f"apr_{uuid4().hex[:16]}"
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO approvals (id, assistant, action, args, reason, "
                "conversation_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    approval_id,
                    assistant,
                    action,
                    json.dumps(args or {}, sort_keys=True, default=str),
                    reason,
                    conversation_id,
                    utc_now_iso(),
                ),
            )
        self._audit.append(
            actor=assistant,
            action="approval.requested",
            target=approval_id,
            detail={"action": action, "reason": reason},
        )
        return self.require(approval_id)

    def list(self, status: str = "pending", limit: int = 50) -> list[Approval]:
        """List approvals, newest first."""
        rows = (
            self._db.connection()
            .execute(
                "SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            )
            .fetchall()
        )
        return [self._approval(row) for row in rows]

    def get(self, approval_id: str) -> Approval | None:
        """Return one approval or ``None``."""
        row = (
            self._db.connection()
            .execute("SELECT * FROM approvals WHERE id = ?", (approval_id,))
            .fetchone()
        )
        return None if row is None else self._approval(row)

    def require(self, approval_id: str) -> Approval:
        """Return one approval or raise ``KeyError``."""
        approval = self.get(approval_id)
        if approval is None:
            raise KeyError(approval_id)
        return approval

    def approve(self, approval_id: str) -> tuple[Approval, dict[str, Any]]:
        """Approve and execute the action; return the approval and the tool result."""
        approval = self.require(approval_id)
        if approval.status != "pending":
            raise ValueError(f"approval {approval_id} is {approval.status}")
        result = tool_registry.execute(self._services, approval.action, approval.args)
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE approvals SET status = 'approved', decided_at = ?, result = ? WHERE id = ?",
                (utc_now_iso(), json.dumps(result, sort_keys=True, default=str), approval_id),
            )
        self._audit.append(
            actor="user",
            action="approval.approved",
            target=approval_id,
            outcome="ok" if "error" not in result else "error",
            detail={"action": approval.action, "result": result},
        )
        return self.require(approval_id), result

    def reject(self, approval_id: str) -> Approval:
        """Reject an action without running it."""
        approval = self.require(approval_id)
        if approval.status != "pending":
            raise ValueError(f"approval {approval_id} is {approval.status}")
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE approvals SET status = 'rejected', decided_at = ? WHERE id = ?",
                (utc_now_iso(), approval_id),
            )
        self._audit.append(
            actor="user",
            action="approval.rejected",
            target=approval_id,
            detail={"action": approval.action},
        )
        return self.require(approval_id)

    @staticmethod
    def _approval(row: Any) -> Approval:
        return Approval(
            id=row["id"],
            assistant=row["assistant"],
            action=row["action"],
            args=json.loads(row["args"]),
            reason=row["reason"],
            status=row["status"],
            conversation_id=row["conversation_id"],
            result=json.loads(row["result"]) if row["result"] else None,
            created_at=row["created_at"],
            decided_at=row["decided_at"],
        )
