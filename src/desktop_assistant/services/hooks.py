"""Change notifications for local scripts.

Services publish an event whenever a task or a calendar entry changes. Two kinds of
subscriber exist: in-process callbacks (used by tests and later milestones) and
loopback HTTP endpoints configured by the user. Delivery happens on a background
thread so a slow script never delays an API response, and the last deliveries are
kept in memory so the user can see what each script was told.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from desktop_assistant.observability.events import utc_now_iso

logger = logging.getLogger(__name__)

MAX_DELIVERY_LOG = 50
DELIVERY_TIMEOUT_S = 2.0
DELIVERY_ATTEMPTS = 2


@dataclass(frozen=True)
class Delivery:
    """One attempted notification to one endpoint."""

    event: str
    url: str
    attempted_at: str
    status: int | None
    error: str | None

    @property
    def delivered(self) -> bool:
        """True when the endpoint answered with a 2xx status."""
        return self.status is not None and 200 <= self.status < 300

    def to_dict(self) -> dict[str, Any]:
        """Return the delivery as JSON-ready data."""
        return {
            "event": self.event,
            "url": self.url,
            "attempted_at": self.attempted_at,
            "status": self.status,
            "error": self.error,
            "delivered": self.delivered,
        }


class EventBus:
    """Publish change notifications to callbacks and to local hook endpoints."""

    def __init__(
        self,
        urls: Iterable[str] = (),
        *,
        timeout_s: float = DELIVERY_TIMEOUT_S,
        attempts: int = DELIVERY_ATTEMPTS,
    ) -> None:
        """Configure the endpoints; nothing is started until the first publish."""
        self.urls = tuple(urls)
        self._timeout_s = timeout_s
        self._attempts = attempts
        self._subscribers: list[Callable[[str, Mapping[str, Any]], None]] = []
        self._lock = threading.Lock()
        self._deliveries: deque[Delivery] = deque(maxlen=MAX_DELIVERY_LOG)
        self._queue: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue()
        self._worker: threading.Thread | None = None

    def subscribe(self, callback: Callable[[str, Mapping[str, Any]], None]) -> None:
        """Register an in-process callback called synchronously on publish."""
        with self._lock:
            self._subscribers.append(callback)

    def publish(self, event: str, data: Mapping[str, Any] | None = None) -> None:
        """Notify subscribers and queue one delivery per configured endpoint."""
        payload = {"event": event, "occurred_at": utc_now_iso(), "data": dict(data or {})}
        with self._lock:
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(event, payload)
            except Exception:
                logger.warning("event subscriber failed for %s", event, exc_info=True)
        if not self.urls:
            return
        self._ensure_worker()
        self._queue.put((event, payload))

    def deliveries(self) -> list[dict[str, Any]]:
        """Return the most recent delivery attempts, newest last."""
        with self._lock:
            return [delivery.to_dict() for delivery in self._deliveries]

    def close(self) -> None:
        """Stop the worker after the queued deliveries are attempted."""
        worker = self._worker
        if worker is None:
            return
        self._queue.put(None)
        worker.join(timeout=5.0)
        self._worker = None

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="hook-delivery", daemon=True)
                self._worker.start()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            event, payload = item
            for url in self.urls:
                self._deliver(event, url, payload)

    def _deliver(self, event: str, url: str, payload: Mapping[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        status: int | None = None
        error: str | None = None
        for attempt in range(self._attempts):
            request = urllib.request.Request(
                url,
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "X-Assistant-Event": event,
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                    status = response.status
                    error = None
                break
            except urllib.error.HTTPError as exc:
                status, error = exc.code, f"HTTP {exc.code}"
                break
            except (urllib.error.URLError, OSError) as exc:
                error = str(getattr(exc, "reason", exc))
                status = None
                if attempt + 1 < self._attempts:
                    time.sleep(0.05)
        with self._lock:
            self._deliveries.append(
                Delivery(
                    event=event,
                    url=url,
                    attempted_at=utc_now_iso(),
                    status=status,
                    error=error,
                )
            )
