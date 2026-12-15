"""A durable job queue on the project's own SQLite storage.

Jobs are claimed under a write transaction, so two workers can never take the same
row. A claimed job carries a lease: if the process dies, the next worker reclaims the
expired lease and the attempt counts as a failure, which is what drives retries.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any
from uuid import uuid4

from desktop_assistant.config import Settings
from desktop_assistant.jobs.models import JOB_STATUSES, Job, JobRun
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.recurrence import parse_instant, to_iso
from desktop_assistant.storage.database import Database

TERMINAL_STATUSES = ("succeeded", "failed", "dead", "cancelled")


def _decode(value: str | None) -> Any:
    return None if value is None else json.loads(value)


class JobQueue:
    """Enqueue, claim, retry and inspect background jobs."""

    def __init__(
        self,
        db: Database,
        recorder: Any = None,
        settings_provider: Callable[[], Settings] | None = None,
        jitter: Callable[[float], float] | None = None,
        hub: Any = None,
    ) -> None:
        """Bind the queue to storage; the clock and jitter are injectable for tests."""
        self._db = db
        self._recorder = recorder
        self._hub = hub
        self._settings = settings_provider or (lambda: Settings(data_dir=db.path.parent))
        self._jitter = jitter or (lambda delay: random.uniform(0.0, delay * 0.1))

    def enqueue(
        self,
        kind: str,
        payload: Mapping[str, Any] | None = None,
        *,
        priority: int = 0,
        run_at: str | None = None,
        max_attempts: int | None = None,
        idempotency_key: str | None = None,
    ) -> Job:
        """Add a job and return it; a repeated idempotency key returns the first one."""
        settings = self._settings()
        now = utc_now_iso()
        job_id = f"job_{uuid4().hex[:16]}"
        with self._db.transaction() as conn:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if existing is not None:
                    return self._job(existing)
            conn.execute(
                "INSERT INTO jobs (id, kind, payload, status, priority, attempts, max_attempts, "
                "run_at, created_at, updated_at, idempotency_key) "
                "VALUES (?, ?, ?, 'queued', ?, 0, ?, ?, ?, ?, ?)",
                (
                    job_id,
                    kind,
                    json.dumps(dict(payload or {}), sort_keys=True),
                    priority,
                    max_attempts or settings.job_max_attempts,
                    run_at or now,
                    now,
                    now,
                    idempotency_key,
                ),
            )
        job = self.require(job_id)
        self._record("job.enqueued", job, priority=priority)
        return job

    def claim(self, worker_id: str, exclude_kinds: tuple[str, ...] = ()) -> Job | None:
        """Take the highest-priority ready job, or ``None`` when there is nothing to do."""
        now = utc_now_iso()
        lease = to_iso(parse_instant(now) + timedelta(seconds=self._settings().job_lease_s))
        excluded = tuple(sorted(set(exclude_kinds)))
        filter_kinds = f"AND kind NOT IN ({', '.join('?' for _ in excluded)})" if excluded else ""
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE status = 'queued' AND run_at <= ? "
                f"AND cancel_requested = 0 {filter_kinds} "
                "ORDER BY priority DESC, run_at ASC, created_at ASC LIMIT 1",
                (now, *excluded),
            ).fetchone()
            if row is None:
                return None
            cursor = conn.execute(
                "UPDATE jobs SET status = 'running', worker_id = ?, started_at = ?, "
                "lease_expires_at = ?, attempts = attempts + 1, updated_at = ? "
                "WHERE id = ? AND status = 'queued'",
                (worker_id, now, lease, now, row["id"]),
            )
            if cursor.rowcount == 0:
                return None
            conn.execute(
                "INSERT INTO job_runs (job_id, attempt, status, started_at) VALUES (?, ?, ?, ?)",
                (row["id"], int(row["attempts"]) + 1, "running", now),
            )
        job = self.require(row["id"])
        self._record("job.started", job, attempt=job.attempts)
        return job

    def heartbeat(self, worker_id: str) -> int:
        """Extend the lease of every job this worker is running."""
        lease = to_iso(
            parse_instant(utc_now_iso()) + timedelta(seconds=self._settings().job_lease_s)
        )
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE jobs SET lease_expires_at = ? WHERE worker_id = ? AND status = 'running'",
                (lease, worker_id),
            )
        return max(cursor.rowcount, 0)

    def update_progress(self, job_id: str, progress: float, message: str | None = None) -> None:
        """Record progress for a running job and announce it on the live feed."""
        value = max(0.0, min(1.0, float(progress)))
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET progress = ?, updated_at = ? WHERE id = ? AND status = 'running'",
                (value, utc_now_iso(), job_id),
            )
        job = self.get(job_id)
        if job is not None:
            self._record("job.progress", job, progress=value, message=message)

    def complete(self, job_id: str, result: Mapping[str, Any] | None = None) -> Job:
        """Mark a job succeeded and close its attempt."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            conn.execute(
                "UPDATE jobs SET status = 'succeeded', progress = 1.0, result = ?, "
                "finished_at = ?, updated_at = ?, lease_expires_at = NULL, worker_id = NULL "
                "WHERE id = ?",
                (json.dumps(dict(result or {}), sort_keys=True), now, now, job_id),
            )
            self._close_attempt(conn, row, "succeeded", now, None)
        job = self.require(job_id)
        self._record("job.succeeded", job, attempts=job.attempts)
        return job

    def fail(self, job_id: str, error: str, *, retry: bool = True) -> Job:
        """Record a failed attempt; requeue with backoff or move the job to dead."""
        job = self.require(job_id)
        if job.cancel_requested:
            return self.mark_cancelled(job_id)
        now = utc_now_iso()
        if retry and job.attempts < job.max_attempts:
            delay = self._backoff(job.attempts)
            run_at = to_iso(parse_instant(now) + timedelta(seconds=delay))
            with self._db.transaction() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'queued', run_at = ?, lease_expires_at = NULL, "
                    "worker_id = NULL, last_error = ?, updated_at = ? WHERE id = ?",
                    (run_at, error, now, job_id),
                )
                self._close_attempt(conn, self._row(job_id), "failed", now, error)
            updated = self.require(job_id)
            self._record(
                "job.retried",
                updated,
                attempt=job.attempts,
                delay_s=round(delay, 3),
                error=error,
            )
            return updated
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'dead', last_error = ?, finished_at = ?, "
                "updated_at = ?, lease_expires_at = NULL, worker_id = NULL WHERE id = ?",
                (error, now, now, job_id),
            )
            self._close_attempt(conn, self._row(job_id), "dead", now, error)
        dead = self.require(job_id)
        self._record("job.dead", dead, attempts=dead.attempts, error=error)
        return dead

    def mark_cancelled(self, job_id: str) -> Job:
        """Cancel a queued or running job."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = self._row(job_id)
            conn.execute(
                "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ?, "
                "lease_expires_at = NULL, worker_id = NULL WHERE id = ?",
                (now, now, job_id),
            )
            self._close_attempt(conn, row, "cancelled", now, None)
        job = self.require(job_id)
        self._record("job.cancelled", job)
        return job

    def release(self, job_id: str) -> Job:
        """Put a just-claimed job back without counting the attempt (used on pause)."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = self._row(job_id)
            conn.execute(
                "UPDATE jobs SET status = 'queued', attempts = MAX(attempts - 1, 0), "
                "worker_id = NULL, lease_expires_at = NULL, started_at = NULL, "
                "updated_at = ? WHERE id = ? AND status = 'running'",
                (now, job_id),
            )
            conn.execute(
                "DELETE FROM job_runs WHERE job_id = ? AND attempt = ?",
                (job_id, row["attempts"]),
            )
        released = self.require(job_id)
        self._record("job.released", released)
        return released

    def cancel(self, job_id: str) -> Job:
        """Ask a job to stop: queued jobs stop now, running jobs at their next check."""
        job = self.require(job_id)
        if job.status in TERMINAL_STATUSES:
            return job
        if job.status == "queued":
            return self.mark_cancelled(job_id)
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET cancel_requested = 1, updated_at = ? WHERE id = ?",
                (utc_now_iso(), job_id),
            )
        requested = self.require(job_id)
        self._record("job.cancel_requested", requested)
        return requested

    def is_cancel_requested(self, job_id: str) -> bool:
        """Return whether a cancellation has been requested."""
        row = (
            self._db.connection()
            .execute("SELECT cancel_requested FROM jobs WHERE id = ?", (job_id,))
            .fetchone()
        )
        return bool(row and row["cancel_requested"])

    def recover_expired(self, now: str | None = None) -> list[str]:
        """Requeue jobs whose worker lease expired (for example after a crash)."""
        moment = now or utc_now_iso()
        rows = (
            self._db.connection()
            .execute(
                "SELECT id FROM jobs WHERE status = 'running' AND lease_expires_at < ?",
                (moment,),
            )
            .fetchall()
        )
        recovered: list[str] = []
        for row in rows:
            self.fail(row["id"], "worker lease expired", retry=True)
            recovered.append(row["id"])
        return recovered

    def retry(self, job_id: str) -> Job:
        """Put a dead or failed job back at the front of the queue."""
        job = self.require(job_id)
        if job.status not in ("dead", "failed", "cancelled"):
            raise ValueError(f"job {job_id} is {job.status}, not retryable")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'queued', attempts = 0, run_at = ?, "
                "last_error = NULL, result = NULL, progress = 0, cancel_requested = 0, "
                "finished_at = NULL, updated_at = ? WHERE id = ?",
                (now, now, job_id),
            )
        requeued = self.require(job_id)
        self._record("job.requeued", requeued)
        return requeued

    def get(self, job_id: str) -> Job | None:
        """Return one job, or ``None``."""
        row = self._db.connection().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return None if row is None else self._job(row)

    def require(self, job_id: str) -> Job:
        """Return one job or raise ``KeyError``."""
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job

    def list(
        self, *, status: str | None = None, kind: str | None = None, limit: int = 50
    ) -> list[Job]:
        """List jobs, newest first, optionally filtered."""
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            if status not in JOB_STATUSES:
                raise ValueError(f"unknown job status {status!r}")
            clauses.append("status = ?")
            params.append(status)
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = (
            self._db.connection()
            .execute(
                f"SELECT * FROM jobs {where} ORDER BY created_at DESC, id DESC LIMIT ?",
                (*params, limit),
            )
            .fetchall()
        )
        return [self._job(row) for row in rows]

    def runs(self, job_id: str) -> list[JobRun]:
        """Return every attempt at one job."""
        rows = (
            self._db.connection()
            .execute("SELECT * FROM job_runs WHERE job_id = ? ORDER BY attempt", (job_id,))
            .fetchall()
        )
        return [
            JobRun(
                id=row["id"],
                job_id=row["job_id"],
                attempt=row["attempt"],
                status=row["status"],
                started_at=row["started_at"],
                finished_at=row["finished_at"],
                duration_ms=row["duration_ms"],
                error=row["error"],
            )
            for row in rows
        ]

    def stats(self) -> dict[str, Any]:
        """Return counts per status plus the age of the oldest ready job."""
        rows = (
            self._db.connection()
            .execute("SELECT status, COUNT(*) AS count FROM jobs GROUP BY status")
            .fetchall()
        )
        counts = {row["status"]: int(row["count"]) for row in rows}
        oldest = (
            self._db.connection()
            .execute("SELECT MIN(run_at) FROM jobs WHERE status = 'queued'")
            .fetchone()[0]
        )
        return {
            "counts": {status: counts.get(status, 0) for status in JOB_STATUSES},
            "oldest_ready": oldest,
            "total": sum(counts.values()),
        }

    def purge_terminal(self, before: str) -> int:
        """Delete finished jobs older than ``before`` (used by retention)."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM jobs WHERE status IN ('succeeded', 'failed', 'dead', 'cancelled') "
                "AND COALESCE(finished_at, updated_at) < ?",
                (before,),
            )
        return max(cursor.rowcount, 0)

    def _backoff(self, attempts: int) -> float:
        settings = self._settings()
        delay = min(
            settings.job_backoff_base_s * (2 ** max(attempts - 1, 0)),
            settings.job_backoff_max_s,
        )
        return delay + self._jitter(delay)

    def _row(self, job_id: str) -> sqlite3.Row:
        row = self._db.connection().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return row

    @staticmethod
    def _close_attempt(
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        status: str,
        finished_at: str,
        error: str | None,
    ) -> None:
        started = row["started_at"]
        duration = None
        if started:
            duration = (
                parse_instant(finished_at) - parse_instant(started)
            ).total_seconds() * 1000.0
        conn.execute(
            "UPDATE job_runs SET status = ?, finished_at = ?, duration_ms = ?, error = ? "
            "WHERE job_id = ? AND attempt = ?",
            (status, finished_at, duration, error, row["id"], row["attempts"]),
        )

    @staticmethod
    def _job(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            kind=row["kind"],
            payload=_decode(row["payload"]) or {},
            status=row["status"],
            priority=row["priority"],
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
            run_at=row["run_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            lease_expires_at=row["lease_expires_at"],
            worker_id=row["worker_id"],
            cancel_requested=bool(row["cancel_requested"]),
            progress=row["progress"],
            result=_decode(row["result"]),
            last_error=row["last_error"],
            idempotency_key=row["idempotency_key"],
        )

    def _record(self, name: str, job: Job, **extra: Any) -> None:
        payload = {
            "job_id": job.id,
            "kind": job.kind,
            "status": job.status,
            "attempts": job.attempts,
            "progress": job.progress,
            **extra,
        }
        if self._hub is not None:
            self._hub.publish(f"job:{job.id}", name, payload)
            self._hub.publish("jobs", name, payload)
        if self._recorder is None:
            return
        self._recorder.record(
            name,
            status=job.status,
            job_id=job.id,
            kind=job.kind,
            attempts=job.attempts,
            progress=job.progress,
            **{key: value for key, value in extra.items() if key not in payload},
        )
