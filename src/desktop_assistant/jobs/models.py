"""Records for background work: jobs, attempts, schedules and uploads."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

JOB_STATUSES = ("queued", "running", "succeeded", "failed", "dead", "cancelled")
CATCH_UP_POLICIES = ("run_late", "drop", "merge")
UPLOAD_STATUSES = ("open", "completed", "cancelled")


@dataclass(frozen=True, slots=True)
class Job:
    """One unit of background work and where it is in its life."""

    id: str
    kind: str
    payload: dict[str, Any]
    status: str
    priority: int
    attempts: int
    max_attempts: int
    run_at: str
    created_at: str
    updated_at: str
    started_at: str | None
    finished_at: str | None
    lease_expires_at: str | None
    worker_id: str | None
    cancel_requested: bool
    progress: float
    result: dict[str, Any] | None
    last_error: str | None
    idempotency_key: str | None


@dataclass(frozen=True, slots=True)
class JobRun:
    """One attempt at running a job."""

    id: int
    job_id: str
    attempt: int
    status: str
    started_at: str
    finished_at: str | None
    duration_ms: float | None
    error: str | None


@dataclass(frozen=True, slots=True)
class Schedule:
    """A one-off or repeating trigger that enqueues jobs."""

    id: str
    kind: str
    payload: dict[str, Any]
    priority: int
    at: str | None
    rule: dict[str, Any] | None
    timezone: str
    next_run_at: str
    last_run_at: str | None
    enabled: bool
    catch_up: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class Upload:
    """A resumable upload in progress or finished."""

    id: str
    workspace: str
    path: str
    declared_size: int
    sha256: str | None
    received: int
    status: str
    content_type: str
    created_at: str
    updated_at: str
    completed_at: str | None
