"""Worker threads that run jobs without starving the API.

Requests are served by the HTTP server's own threads; these workers are a separate,
bounded pool, so a burst of background work can slow the queue but never the API.
Each worker holds a lease on the job it runs and keeps it fresh while working.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from desktop_assistant.config import Settings
from desktop_assistant.jobs.handlers import DEFAULT_HANDLERS
from desktop_assistant.jobs.models import Job
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.jobs.streams import EventHub
from desktop_assistant.services import Services

logger = logging.getLogger(__name__)

CANCEL_CHECK_INTERVAL_S = 0.25
IDLE_SLEEP_S = 0.05


class JobCancelled(Exception):
    """Raised by a handler when the user asked the job to stop."""


@dataclass
class JobContext:
    """What a handler may do: read services, report progress, emit chunks, stop."""

    job: Job
    services: Services
    queue: JobQueue
    hub: EventHub
    settings: Settings
    _cancelled: bool = False
    _last_check: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def check_cancelled(self) -> None:
        """Raise :class:`JobCancelled` when a cancellation has been requested."""
        with self._lock:
            now = time.monotonic()
            if now - self._last_check >= CANCEL_CHECK_INTERVAL_S:
                self._cancelled = self.queue.is_cancel_requested(self.job.id)
                self._last_check = now
        if self._cancelled:
            raise JobCancelled(self.job.id)

    def progress(self, value: float, message: str | None = None) -> None:
        """Report progress for this job."""
        self.queue.update_progress(self.job.id, value, message)
        if message is not None:
            self.emit("progress", {"value": value, "message": message})

    def emit(self, event: str, data: Mapping[str, Any]) -> None:
        """Send one event to clients watching this job."""
        self.hub.publish(f"job:{self.job.id}", event, dict(data))


class JobRunner:
    """A fixed pool of worker threads draining the queue."""

    def __init__(
        self,
        queue: JobQueue,
        services: Services,
        hub: EventHub,
        recorder: Any = None,
        settings_provider: Callable[[], Settings] | None = None,
        handlers: Mapping[str, Callable[[JobContext], dict[str, Any]]] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Configure the pool; nothing starts until :meth:`start`."""
        self._queue = queue
        self._services = services
        self._hub = hub
        self._recorder = recorder
        self._settings = settings_provider or (
            lambda: Settings(data_dir=services.storage.db.path.parent)
        )
        self._handlers = dict(handlers or DEFAULT_HANDLERS)
        self._clock = clock or time.monotonic
        self._stop = threading.Event()
        self._paused_kinds: set[str] = set()
        self._paused_all = False
        self._threads: list[threading.Thread] = []
        self._keeper: threading.Thread | None = None
        self._worker_ids: list[str] = []
        self._prefix = f"w{uuid4().hex[:6]}"

    @property
    def paused(self) -> bool:
        """True when the whole queue is paused."""
        return self._paused_all

    @property
    def paused_kinds(self) -> set[str]:
        """Kinds that are paused while the rest of the queue keeps running."""
        return set(self._paused_kinds)

    def start(self) -> JobRunner:
        """Start the worker threads and the lease keeper."""
        if self._threads:
            return self
        count = max(1, self._settings().workers)
        self._stop.clear()
        self._worker_ids = [f"{self._prefix}-{index}" for index in range(count)]
        for worker_id in self._worker_ids:
            thread = threading.Thread(
                target=self._work, args=(worker_id,), name=f"job-{worker_id}", daemon=True
            )
            thread.start()
            self._threads.append(thread)
        self._keeper = threading.Thread(target=self._keep_leases, name="job-leases", daemon=True)
        self._keeper.start()
        return self

    def stop(self, timeout: float = 5.0) -> None:
        """Stop claiming new work and wait for the workers to finish."""
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout)
        self._threads = []
        if self._keeper is not None:
            self._keeper.join(timeout)
            self._keeper = None

    def pause(self, kind: str | None = None) -> None:
        """Pause one kind, or everything when no kind is given."""
        if kind is None:
            self._paused_all = True
        else:
            self._paused_kinds.add(kind)

    def resume(self, kind: str | None = None) -> None:
        """Resume one kind, or everything when no kind is given."""
        if kind is None:
            self._paused_all = False
            self._paused_kinds.clear()
        else:
            self._paused_kinds.discard(kind)

    def _work(self, worker_id: str) -> None:
        while not self._stop.is_set():
            if self._paused_all:
                self._stop.wait(IDLE_SLEEP_S)
                continue
            job = self._queue.claim(worker_id, exclude_kinds=tuple(self._paused_kinds))
            if job is None:
                self._stop.wait(IDLE_SLEEP_S)
                continue
            if self._paused_all or job.kind in self._paused_kinds:
                # A pause that landed between the claim and here: hand it back.
                self._queue.release(job.id)
                continue
            self._execute(job)

    def _execute(self, job: Job) -> None:
        handler = self._handlers.get(job.kind)
        if handler is None:
            self._queue.fail(job.id, f"no handler registered for {job.kind!r}", retry=False)
            return
        context = JobContext(
            job=job,
            services=self._services,
            queue=self._queue,
            hub=self._hub,
            settings=self._settings(),
        )
        self._hub.publish(f"job:{job.id}", "job.running", {"job_id": job.id, "kind": job.kind})
        try:
            if self._recorder is not None:
                with self._recorder.span("job.run", kind=job.kind, job_id=job.id) as span:
                    result = handler(context) or {}
                    span.set_attr("attempts", job.attempts)
            else:
                result = handler(context) or {}
            self._queue.complete(job.id, result)
        except JobCancelled:
            self._queue.mark_cancelled(job.id)
        except Exception as exc:
            logger.exception("job %s (%s) failed", job.id, job.kind)
            self._queue.fail(job.id, f"{type(exc).__name__}: {exc}")

    def _keep_leases(self) -> None:
        while not self._stop.is_set():
            interval = max(1.0, self._settings().job_lease_s / 3)
            if self._stop.wait(interval):
                return
            for worker_id in self._worker_ids:
                try:
                    self._queue.heartbeat(worker_id)
                except Exception:  # a lease heartbeat must never kill the keeper
                    logger.warning("lease heartbeat failed for %s", worker_id, exc_info=True)
