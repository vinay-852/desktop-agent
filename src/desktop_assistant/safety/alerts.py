"""Alerts for unusual spend and unusual file access."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database


class AlertService:
    """Raise, list and acknowledge alerts, one per kind per day."""

    def __init__(self, db: Database, hub: Any = None) -> None:
        """Bind the service to storage and the live feed."""
        self._db = db
        self._hub = hub

    def raise_alert(
        self, kind: str, message: str, detail: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """Create an alert unless the same kind is already open today."""
        today = datetime.now(UTC).date().isoformat()
        existing = (
            self._db.connection()
            .execute(
                "SELECT id FROM alerts WHERE kind = ? AND created_at LIKE ? AND status = 'open'",
                (kind, f"{today}%"),
            )
            .fetchone()
        )
        if existing is not None:
            return None
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO alerts (kind, message, detail, created_at) VALUES (?, ?, ?, ?)",
                (kind, message[:500], json.dumps(detail or {}, sort_keys=True), utc_now_iso()),
            )
        alert = {
            "id": int(cursor.lastrowid or 0),
            "kind": kind,
            "message": message,
            "detail": detail or {},
            "status": "open",
        }
        if self._hub is not None:
            self._hub.publish("safety", "alert.raised", alert)
        return alert

    def check_spend(self, spent_today: float, threshold: float) -> dict[str, Any] | None:
        """Raise a spend alert when today's total passes the threshold."""
        if threshold <= 0 or spent_today < threshold:
            return None
        return self.raise_alert(
            "spend",
            f"today's model spend is ${spent_today:.2f}, above the ${threshold:.2f} threshold",
            {"spent_today": round(spent_today, 6), "threshold": threshold},
        )

    def check_file_access(self, files_read: int, threshold: int) -> dict[str, Any] | None:
        """Raise an alert when one indexing run reads an unusual number of files."""
        if files_read <= threshold:
            return None
        return self.raise_alert(
            "file_access",
            f"an indexing run read {files_read} files, above the {threshold} threshold",
            {"files_read": files_read, "threshold": threshold},
        )

    def list(self, status: str = "open", limit: int = 50) -> list[dict[str, Any]]:
        """List alerts, newest first."""
        rows = (
            self._db.connection()
            .execute(
                "SELECT * FROM alerts WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            )
            .fetchall()
        )
        return [
            {
                "id": row["id"],
                "kind": row["kind"],
                "message": row["message"],
                "detail": json.loads(row["detail"]),
                "status": row["status"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def acknowledge(self, alert_id: int) -> bool:
        """Mark an alert as seen."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE alerts SET status = 'acknowledged', acknowledged_at = ? WHERE id = ?",
                (utc_now_iso(), alert_id),
            )
        return cursor.rowcount > 0


class SafetyMonitor:
    """Watch spend and file access, and raise an alert when a threshold is crossed."""

    def __init__(self, db: Database, alerts: AlertService, settings_provider: Any) -> None:
        """Bind the monitor to storage, the alert service and the settings."""
        self._db = db
        self._alerts = alerts
        self._settings = settings_provider

    def spend_today(self, assistant: str | None = None) -> float:
        """Return today's model spend, optionally for one assistant."""
        today = datetime.now(UTC).date().isoformat()
        clause = "WHERE created_at LIKE ?"
        params: list[Any] = [f"{today}%"]
        if assistant:
            clause += " AND assistant = ?"
            params.append(assistant)
        row = (
            self._db.connection()
            .execute(f"SELECT COALESCE(SUM(cost_usd), 0) FROM llm_calls {clause}", params)
            .fetchone()
        )
        return float(row[0] or 0.0)

    def after_call(self, assistant: str, cost: float) -> None:
        """Check today's spend after a model call."""
        settings = self._settings()
        self._alerts.check_spend(
            self.spend_today(), float(getattr(settings, "spend_alert_usd", 0.0))
        )

    def after_index(self, files_read: int) -> None:
        """Check how many files one indexing run touched."""
        settings = self._settings()
        self._alerts.check_file_access(
            files_read, int(getattr(settings, "file_access_alert_threshold", 200))
        )
