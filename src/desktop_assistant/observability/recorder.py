"""Event recorder: appends events to a run, measures spans and writes a summary.

Run creation is **lazy**: a ``Recorder`` touches the filesystem only when the first
event (or span) is recorded, so a read-only command such as ``doctor`` leaves no run
directory behind. ``run`` materialises the run on demand, while ``run_id`` and
``run_dir`` stay ``None`` until something is recorded.

Recording never breaks the caller: I/O and serialisation failures are logged as
warnings and surface as ``None`` from ``record``.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from desktop_assistant.observability.events import Event, utc_now_iso
from desktop_assistant.observability.run import (
    EVENTS_FILE,
    SUMMARY_FILE,
    RunContext,
    _write_private,
    create_run,
    new_run_id,
)
from desktop_assistant.paths import runs_dir

_LOG = logging.getLogger(__name__)


class Span:
    """A timed block that records exactly one event when it exits.

    When an exception propagates out of the block the event status becomes
    ``error`` and the exception type name is stored under ``attrs["error"]``;
    the exception itself is re-raised unchanged.
    """

    def __init__(
        self, recorder: Recorder, name: str, attrs: Mapping[str, Any], start: float
    ) -> None:
        self._recorder = recorder
        self.name = name
        self.start = start
        self._attrs: dict[str, Any] = dict(attrs)
        self._status = "ok"
        self._cost_usd = 0.0

    def set_attr(self, key: str, value: Any) -> None:
        """Attach ``value`` to the event recorded on exit."""
        self._attrs[key] = value

    def add_cost(self, usd: float) -> None:
        """Add ``usd`` to the cost reported by this span."""
        self._cost_usd += float(usd)

    def set_status(self, status: str) -> None:
        """Override the status recorded on exit (an exception still forces ``error``)."""
        self._status = status

    def __enter__(self) -> Span:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: Any,
    ) -> bool:
        duration_ms = (self._recorder._clock() - self.start) * 1000.0
        status = self._status
        if exc_type is not None:
            status = "error"
            self._attrs["error"] = exc_type.__name__
        self._recorder._emit(
            self.name,
            status=status,
            duration_ms=duration_ms,
            cost_usd=self._cost_usd or None,
            level="info",
            attrs=self._attrs,
        )
        return False


class Recorder:
    """Appends events to one run directory and aggregates their totals."""

    def __init__(
        self,
        data_dir: Path,
        meta: Mapping[str, Any] | None = None,
        enabled: bool = True,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._meta = dict(meta or {})
        self._enabled = enabled
        self._clock = clock or time.perf_counter
        self._started_perf = self._clock()
        self._lock = threading.Lock()
        self._run: RunContext | None = None
        self._seq = 0
        self._event_count = 0
        self._total_cost_usd = 0.0
        self._total_duration_ms = 0.0
        self._status_counts: dict[str, int] = {}
        self._closed = False

    @property
    def run(self) -> RunContext:
        """Return the run context, creating the run directory on first access."""
        with self._lock:
            return self._ensure_run()

    @property
    def run_id(self) -> str | None:
        """Return the run id, or ``None`` while nothing has been recorded."""
        run = self._run
        return run.run_id if run is not None else None

    @property
    def run_dir(self) -> Path | None:
        """Return the run directory, or ``None`` while nothing has been recorded."""
        run = self._run
        return run.run_dir if run is not None else None

    @property
    def total_cost_usd(self) -> float:
        """Return the summed cost of all recorded events."""
        return self._total_cost_usd

    @property
    def event_count(self) -> int:
        """Return how many events were recorded so far."""
        return self._event_count

    def record(
        self,
        name: str,
        status: str = "ok",
        duration_ms: float | None = None,
        cost_usd: float | None = None,
        level: str = "info",
        **attrs: Any,
    ) -> Event | None:
        """Append one event to ``events.jsonl`` and return it, or ``None`` if not written."""
        return self._emit(
            name,
            status=status,
            duration_ms=duration_ms,
            cost_usd=cost_usd,
            level=level,
            attrs=attrs,
        )

    def _emit(
        self,
        name: str,
        *,
        status: str,
        duration_ms: float | None,
        cost_usd: float | None,
        level: str,
        attrs: Mapping[str, Any],
    ) -> Event | None:
        """Write one event, swallowing I/O failures. Attributes cannot collide with keywords."""
        if not self._enabled or self._closed:
            return None
        try:
            with self._lock:
                return self._append_event(name, status, duration_ms, cost_usd, level, attrs)
        except Exception:
            _LOG.warning("observability: failed to record event %r", name, exc_info=True)
            return None

    def span(self, name: str, **attrs: Any) -> Span:
        """Open a span; it records one event when its block exits."""
        return Span(self, name, attrs, self._clock())

    def close(self) -> None:
        """Record the final ``run.finished`` event, write ``summary.json``; idempotent."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            run = self._run
            if not self._enabled or run is None:
                return
            try:
                elapsed_ms = (self._clock() - self._started_perf) * 1000.0
                self._append_event("run.finished", "ok", elapsed_ms, None, "info", {})
                summary = {
                    "run_id": run.run_id,
                    "started_at": run.started_at,
                    "finished_at": utc_now_iso(),
                    "event_count": self._event_count,
                    "total_cost_usd": round(self._total_cost_usd, 6),
                    "total_duration_ms": round(self._total_duration_ms, 3),
                    "status_counts": dict(self._status_counts),
                    "errors": self._status_counts.get("error", 0),
                }
                _write_private(
                    run.run_dir / SUMMARY_FILE, json.dumps(summary, indent=2, sort_keys=True) + "\n"
                )
            except Exception:
                _LOG.warning("observability: failed to close run %r", run.run_id, exc_info=True)

    def __enter__(self) -> Recorder:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: Any,
    ) -> bool:
        self.close()
        return False

    def _ensure_run(self) -> RunContext:
        """Return the run context, materialising it (and the directory) once."""
        if self._run is None:
            if self._enabled:
                self._run = create_run(self._data_dir, self._meta)
            else:
                # A disabled recorder keeps an in-memory context: run_id stays usable
                # without ever touching the filesystem.
                run_id = new_run_id()
                self._run = RunContext(
                    run_id=run_id,
                    run_dir=runs_dir(self._data_dir) / run_id,
                    started_at=utc_now_iso(),
                    meta=dict(self._meta),
                )
        return self._run

    def _append_event(
        self,
        name: str,
        status: str,
        duration_ms: float | None,
        cost_usd: float | None,
        level: str,
        attrs: Mapping[str, Any],
    ) -> Event:
        """Write one event line and update the running totals. Caller holds ``_lock``."""
        run = self._ensure_run()
        event = Event(
            seq=self._seq + 1,
            ts=utc_now_iso(),
            run_id=run.run_id,
            name=name,
            status=status,
            duration_ms=duration_ms,
            cost_usd=cost_usd,
            level=level,
            attrs=dict(attrs),
        )
        line = json.dumps(event.to_dict(), ensure_ascii=False, default=str, separators=(",", ":"))
        descriptor = os.open(
            run.run_dir / EVENTS_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
        )
        with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
            handle.write(f"{line}\n")
            handle.flush()

        self._seq = event.seq
        self._event_count += 1
        if cost_usd is not None:
            self._total_cost_usd += float(cost_usd)
        if duration_ms is not None:
            self._total_duration_ms += float(duration_ms)
        self._status_counts[status] = self._status_counts.get(status, 0) + 1
        return event


class NullRecorder(Recorder):
    """Recorder that writes nothing, so callers never need ``None`` checks."""

    def __init__(self) -> None:
        # The placeholder data directory is never used: a null recorder records nothing.
        super().__init__(data_dir=Path(), enabled=False)


_config_lock = threading.Lock()
_recorder: Recorder | None = None


def configure_recorder(
    data_dir: Path, enabled: bool = True, meta: Mapping[str, Any] | None = None
) -> Recorder:
    """Install a fresh recorder for ``data_dir``, closing the previous one."""
    global _recorder
    recorder = Recorder(data_dir, meta=meta, enabled=enabled)
    with _config_lock:
        previous, _recorder = _recorder, recorder
    if previous is not None:
        previous.close()
    return recorder


def get_recorder() -> Recorder:
    """Return the configured recorder, falling back to a shared ``NullRecorder``."""
    global _recorder
    with _config_lock:
        if _recorder is None:
            _recorder = NullRecorder()
        return _recorder


def reset_recorder() -> None:
    """Close and forget the configured recorder (test helper)."""
    global _recorder
    with _config_lock:
        previous, _recorder = _recorder, None
    if previous is not None:
        previous.close()


def record(
    name: str,
    status: str = "ok",
    duration_ms: float | None = None,
    cost_usd: float | None = None,
    level: str = "info",
    **attrs: Any,
) -> Event | None:
    """Record an event on the configured recorder."""
    return get_recorder().record(
        name, status=status, duration_ms=duration_ms, cost_usd=cost_usd, level=level, **attrs
    )
