"""Schedules that turn into jobs, including reminders and the daily briefing.

Recurring schedules reuse the calendar's recurrence rules, so a 07:00 briefing stays
at 07:00 across a clock change. Work missed while the process was off follows the
policy stored with the schedule: run late, drop, or merge into one run.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any
from uuid import uuid4

from desktop_assistant.config import Settings
from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.jobs.models import CATCH_UP_POLICIES, Job, Schedule
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.jobs.streams import EventHub
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.recurrence import (
    RecurrenceRule,
    next_occurrence,
    parse_instant,
    to_iso,
)
from desktop_assistant.storage import Storage

logger = logging.getLogger(__name__)

TICK_S = 30.0


class Scheduler:
    """Fire due schedules and compute their next run."""

    def __init__(
        self,
        storage: Storage,
        queue: JobQueue,
        hub: EventHub,
        settings_provider: Callable[[], Settings] | None = None,
    ) -> None:
        """Bind the scheduler to storage, the queue and the feed."""
        self._storage = storage
        self._queue = queue
        self._hub = hub
        self._settings = settings_provider or (lambda: Settings(data_dir=storage.db.path.parent))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> Scheduler:
        """Check for due schedules in a background thread."""
        if self._thread is not None:
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="scheduler", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the background thread."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("scheduler tick failed")
            self._stop.wait(max(1.0, self._settings().scheduler_interval_s))

    def tick(self, now: str | None = None) -> list[Job]:
        """Fire every due schedule and move each one to its next run."""
        moment = parse_instant(now or utc_now_iso())
        rows = (
            self._storage.db.connection()
            .execute(
                "SELECT * FROM schedules WHERE enabled = 1 AND next_run_at <= ? "
                "ORDER BY next_run_at ASC",
                (to_iso(moment),),
            )
            .fetchall()
        )
        fired: list[Job] = []
        for row in rows:
            schedule = self._schedule(row)
            late_s = (moment - parse_instant(schedule.next_run_at)).total_seconds()
            if not (schedule.catch_up == "drop" and late_s > self._settings().scheduler_interval_s):
                payload = dict(schedule.payload)
                if schedule.catch_up == "merge":
                    payload["missed"] = True
                job = self._queue.enqueue(schedule.kind, payload, priority=schedule.priority)
                fired.append(job)
                self._hub.publish(
                    "schedules",
                    "schedule.fired",
                    {"schedule_id": schedule.id, "kind": schedule.kind, "job_id": job.id},
                )
            next_run = self._next(schedule, moment)
            with self._storage.db.transaction() as conn:
                conn.execute(
                    "UPDATE schedules SET last_run_at = ?, next_run_at = ?, enabled = ?, "
                    "updated_at = ? WHERE id = ?",
                    (
                        utc_now_iso(),
                        to_iso(next_run) if next_run else schedule.next_run_at,
                        1 if next_run else 0,
                        utc_now_iso(),
                        schedule.id,
                    ),
                )
        return fired

    def create(
        self,
        kind: str,
        payload: Mapping[str, Any] | None = None,
        *,
        at: str | None = None,
        rule: Mapping[str, Any] | None = None,
        timezone: str = "UTC",
        priority: int = 0,
        catch_up: str = "run_late",
        now: str | None = None,
    ) -> Schedule:
        """Create a one-off (``at``) or repeating (``rule``) schedule."""
        if not isinstance(kind, str) or not kind.strip():
            raise ValidationError("kind must not be empty", field="kind")
        if catch_up not in CATCH_UP_POLICIES:
            raise ValidationError(
                f"catch_up must be one of {', '.join(CATCH_UP_POLICIES)}", field="catch_up"
            )
        if rule is None and not at:
            raise ValidationError("a one-off schedule needs at", field="at")
        try:
            moment = parse_instant(now or utc_now_iso())
            start = parse_instant(at) if at else moment
        except ValueError as exc:
            raise ValidationError(str(exc), field="at") from exc
        parsed_rule = None
        if rule is not None:
            try:
                parsed_rule = RecurrenceRule.from_dict(
                    {**dict(rule), "timezone": timezone or rule.get("timezone", "UTC")}
                )
            except ValueError as exc:
                raise ValidationError(str(exc), field="rule") from exc
        next_run = (
            next_occurrence(parsed_rule, start, after=moment - timedelta(milliseconds=1))
            if parsed_rule
            else start
        )
        schedule_id = f"sch_{uuid4().hex[:16]}"
        created = utc_now_iso()
        with self._storage.db.transaction() as conn:
            conn.execute(
                "INSERT INTO schedules (id, kind, payload, priority, at, rule, timezone, "
                "next_run_at, enabled, catch_up, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    schedule_id,
                    kind,
                    json.dumps(dict(payload or {}), sort_keys=True),
                    priority,
                    to_iso(start),
                    json.dumps(parsed_rule.to_dict(), sort_keys=True) if parsed_rule else None,
                    parsed_rule.timezone if parsed_rule else timezone,
                    to_iso(next_run or start),
                    catch_up,
                    created,
                    created,
                ),
            )
        schedule = self.require(schedule_id)
        self._hub.publish(
            "schedules", "schedule.created", {"schedule_id": schedule.id, "kind": schedule.kind}
        )
        return schedule

    def list(self, *, enabled: bool | None = None, limit: int = 50) -> list[Schedule]:
        """List schedules, soonest first."""
        clause = "" if enabled is None else "WHERE enabled = ?"
        params: tuple[Any, ...] = () if enabled is None else (1 if enabled else 0,)
        rows = (
            self._storage.db.connection()
            .execute(
                f"SELECT * FROM schedules {clause} ORDER BY next_run_at ASC LIMIT ?",
                (*params, limit),
            )
            .fetchall()
        )
        return [self._schedule(row) for row in rows]

    def get(self, schedule_id: str) -> Schedule | None:
        """Return one schedule or ``None``."""
        row = (
            self._storage.db.connection()
            .execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,))
            .fetchone()
        )
        return None if row is None else self._schedule(row)

    def require(self, schedule_id: str) -> Schedule:
        """Return one schedule or raise ``NotFoundError``."""
        schedule = self.get(schedule_id)
        if schedule is None:
            raise NotFoundError("schedule", schedule_id)
        return schedule

    def delete(self, schedule_id: str) -> None:
        """Remove a schedule; jobs it already enqueued are unaffected."""
        with self._storage.db.transaction() as conn:
            cursor = conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
        if cursor.rowcount == 0:
            raise NotFoundError("schedule", schedule_id)
        self._hub.publish("schedules", "schedule.deleted", {"schedule_id": schedule_id})

    def run_now(self, schedule_id: str) -> Job:
        """Enqueue a schedule immediately without changing its next run."""
        schedule = self.require(schedule_id)
        job = self._queue.enqueue(schedule.kind, schedule.payload, priority=schedule.priority)
        with self._storage.db.transaction() as conn:
            conn.execute(
                "UPDATE schedules SET last_run_at = ?, updated_at = ? WHERE id = ?",
                (utc_now_iso(), utc_now_iso(), schedule_id),
            )
        self._hub.publish(
            "schedules",
            "schedule.fired",
            {"schedule_id": schedule_id, "kind": schedule.kind, "job_id": job.id},
        )
        return job

    @staticmethod
    def _next(schedule: Schedule, moment: Any) -> Any:
        if not schedule.rule:
            return None
        rule = RecurrenceRule.from_dict(schedule.rule)
        start = parse_instant(schedule.at or schedule.created_at)
        return next_occurrence(rule, start, after=moment)

    @staticmethod
    def _schedule(row: Any) -> Schedule:
        return Schedule(
            id=row["id"],
            kind=row["kind"],
            payload=json.loads(row["payload"]),
            priority=row["priority"],
            at=row["at"],
            rule=json.loads(row["rule"]) if row["rule"] else None,
            timezone=row["timezone"],
            next_run_at=row["next_run_at"],
            last_run_at=row["last_run_at"],
            enabled=bool(row["enabled"]),
            catch_up=row["catch_up"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
