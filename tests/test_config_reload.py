"""Tests for live settings reload and the polling settings watcher."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from desktop_assistant.config import RELOAD_SAFE, ReloadResult, SettingsManager, SettingsWatcher

WATCH_INTERVAL_S = 0.02
WATCH_TIMEOUT_S = 3.0


def _rewrite(path: Path, text: str) -> None:
    """Rewrite a config file and bump its mtime so a poller cannot miss the edit."""
    path.write_text(text, encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))


def test_reload_applies_a_safe_change_live(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()

    _rewrite(path, 'log_level = "DEBUG"\n')
    result = manager.reload()

    assert result.changed["log_level"] == ("INFO", "DEBUG")
    assert result.applied is True
    assert manager.settings.log_level == "DEBUG"


def test_reload_notifies_subscribers(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()
    received: list[ReloadResult] = []
    manager.subscribe(received.append)

    _rewrite(path, 'log_level = "WARNING"\n')
    result = manager.reload()

    assert received == [result]


def test_reload_updates_the_origins(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()
    assert manager.origins["log_format"] == "defaults"

    _rewrite(data_dir / "config.toml", 'log_level = "INFO"\nlog_format = "json"\n')
    manager.reload()

    assert manager.origins["log_format"] == "config file"


def test_reload_of_data_dir_requires_a_restart(
    make_manager: Callable[..., SettingsManager], data_dir: Path, tmp_path: Path
) -> None:
    manager = make_manager()

    manager.set_cli_overrides({"data_dir": str(tmp_path / "moved")})
    result = manager.reload()

    assert result.requires_restart == ("data_dir",)
    assert result.applied is False
    assert manager.settings.data_dir == data_dir


def test_reload_of_log_rotate_bytes_is_applied_live(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config("log_rotate_bytes = 5000000\n", data_dir / "config.toml")
    manager = make_manager()
    assert "log_rotate_bytes" in RELOAD_SAFE

    _rewrite(path, "log_rotate_bytes = 2048\n")
    result = manager.reload()

    assert result.applied is True
    assert manager.settings.log_rotate_bytes == 2048


def test_an_invalid_edit_keeps_the_previous_settings(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()

    _rewrite(path, 'log_level = "bogus"\n')
    result = manager.reload()

    assert result.problems
    assert "log_level" in result.problems[0]
    assert result.changed == {}
    assert result.applied is False
    assert manager.settings.log_level == "INFO"


def test_a_subscriber_that_raises_does_not_break_the_reload(
    make_manager: Callable[..., SettingsManager],
    data_dir: Path,
    write_config: Callable[..., Path],
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()
    calls: list[ReloadResult] = []

    def explode(result: ReloadResult) -> None:
        raise RuntimeError("subscriber failed")

    manager.subscribe(explode)
    manager.subscribe(calls.append)

    _rewrite(path, 'log_level = "DEBUG"\n')
    with caplog.at_level(logging.ERROR):
        result = manager.reload()

    assert calls == [result]
    assert manager.settings.log_level == "DEBUG"
    assert "subscriber failed" in caplog.text


def test_the_watcher_reports_a_file_edit(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n', data_dir / "config.toml")
    manager = make_manager()
    seen: list[ReloadResult] = []
    arrived = threading.Event()

    def on_change(result: ReloadResult) -> None:
        seen.append(result)
        arrived.set()

    watcher = SettingsWatcher(manager, interval_s=WATCH_INTERVAL_S, on_change=on_change)
    try:
        watcher.start()
        _rewrite(path, 'log_level = "DEBUG"\n')
        assert arrived.wait(WATCH_TIMEOUT_S), "the watcher did not report the edit"
    finally:
        watcher.stop()

    assert seen[0].changed["log_level"] == ("INFO", "DEBUG")
    assert manager.settings.log_level == "DEBUG"


def test_the_watcher_picks_up_a_config_file_that_appears_after_start(
    make_manager: Callable[..., SettingsManager], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    manager = make_manager()
    assert manager.config_file is None
    arrived = threading.Event()
    watcher = SettingsWatcher(
        manager, interval_s=WATCH_INTERVAL_S, on_change=lambda result: arrived.set()
    )
    try:
        watcher.start()
        write_config('log_level = "DEBUG"\n', data_dir / "config.toml")
        assert arrived.wait(WATCH_TIMEOUT_S), "the watcher did not notice the new file"
    finally:
        watcher.stop()

    assert manager.config_file == data_dir / "config.toml"
    assert manager.settings.log_level == "DEBUG"


def test_the_watcher_start_and_stop_are_idempotent(
    make_manager: Callable[..., SettingsManager],
) -> None:
    watcher = SettingsWatcher(make_manager(), interval_s=WATCH_INTERVAL_S)
    try:
        watcher.start()
        watcher.start()
        threads = [item for item in threading.enumerate() if item.name == "settings-watcher"]
        assert len(threads) == 1
        assert watcher.running is True
    finally:
        watcher.stop()
    watcher.stop()

    assert watcher.running is False


def test_the_watcher_thread_is_a_daemon_that_stops(
    make_manager: Callable[..., SettingsManager],
) -> None:
    watcher = SettingsWatcher(make_manager(), interval_s=WATCH_INTERVAL_S)
    watcher.start()
    thread = next(item for item in threading.enumerate() if item.name == "settings-watcher")

    watcher.stop()

    assert thread.daemon is True
    assert thread.is_alive() is False
    assert watcher.running is False
