"""Polling watcher that reloads settings when the config file changes."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from types import TracebackType

from desktop_assistant.config.manager import ReloadResult, SettingsManager

logger = logging.getLogger(__name__)


class SettingsWatcher:
    """Watch the config file and reload settings when it changes."""

    def __init__(
        self,
        manager: SettingsManager,
        interval_s: float | None = None,
        on_change: Callable[[ReloadResult], None] | None = None,
    ) -> None:
        """Poll ``manager`` every ``interval_s`` seconds, or the configured watch interval."""
        self._manager = manager
        self._interval_s = interval_s
        self._on_change = on_change
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        """True while the poller thread is alive."""
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the poller; calling this again while it runs does nothing."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run, name="settings-watcher", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop the poller and wait up to ``timeout`` seconds for the thread to exit."""
        with self._lock:
            thread, self._thread = self._thread, None
            self._stop_event.set()
        if thread is not None:
            thread.join(timeout)

    def __enter__(self) -> SettingsWatcher:
        """Start watching and return the watcher."""
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop watching when leaving the context."""
        self.stop()

    def _interval(self) -> float:
        if self._interval_s is not None:
            return self._interval_s
        return self._manager.settings.config_watch_interval_s

    def _stamp(self) -> tuple[tuple[str, int], ...]:
        stamps: list[tuple[str, int]] = []
        for path in self._manager.config_candidates():
            try:
                stamps.append((str(path), path.stat().st_mtime_ns))
            except OSError:
                stamps.append((str(path), 0))
        return tuple(stamps)

    def _run(self) -> None:
        last_stamp = self._stamp()
        while not self._stop_event.is_set():
            if self._stop_event.wait(self._interval()):
                return
            try:
                stamp = self._stamp()
                if stamp == last_stamp:
                    continue
                last_stamp = stamp
                self._publish(self._manager.reload())
            except Exception:
                logger.exception("settings watcher iteration failed")

    def _publish(self, result: ReloadResult) -> None:
        if self._on_change is not None:
            self._on_change(result)
