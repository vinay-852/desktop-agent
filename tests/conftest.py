"""Shared fixtures for the M1 test suite.

Every test runs against a throw-away data directory, an empty ``DA_*`` environment
and a temporary working directory, so no test can read or write the real user data
directory or depend on ambient configuration. Log handlers are removed and closed
after each test so ``filterwarnings=["error"]`` never trips on a ``ResourceWarning``.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from desktop_assistant import secrets
from desktop_assistant.api.app import Application
from desktop_assistant.api.routes import build_router
from desktop_assistant.config import SettingsManager, reset_settings_manager
from desktop_assistant.config.schema import Settings
from desktop_assistant.logging_setup import get_logger
from desktop_assistant.observability import configure_recorder, reset_recorder
from desktop_assistant.runtime import Runtime
from desktop_assistant.services import Services
from desktop_assistant.storage import Storage
from support.mocks import FakeClock, mock_server

__all__ = ["mock_server"]

#: An obvious dummy credential: it is never a real key, only a value to hunt for.
DUMMY_API_KEY = "sk-test-dummy-not-a-real-key"


@pytest.fixture(autouse=True)
def hermetic_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every ``DA_*`` variable and point the platform defaults at ``tmp_path``."""
    for name in [key for key in os.environ if key.startswith("DA_")]:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    # The project config candidate is <cwd>/config/config.toml: keep it inside tmp_path.
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def clean_process_state() -> Iterator[None]:
    """Reset the process-wide manager, recorder and secret registry around each test."""
    secrets.clear_secrets()
    reset_settings_manager()
    reset_recorder()
    yield
    reset_recorder()
    reset_settings_manager()
    secrets.clear_secrets()


@pytest.fixture(autouse=True)
def logging_cleanup() -> Iterator[None]:
    """Close every handler installed on the package logger after each test."""
    yield
    logger = get_logger()
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.NOTSET)
    logger.propagate = True


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """Return a data directory path inside ``tmp_path``; nothing creates it."""
    return tmp_path / "data"


@pytest.fixture
def dummy_key() -> str:
    """Return the dummy API key used to hunt for leaks."""
    return DUMMY_API_KEY


@pytest.fixture
def fake_clock() -> FakeClock:
    """Return a deterministic clock for timing assertions."""
    return FakeClock()


@pytest.fixture
def write_config(tmp_path: Path) -> Callable[..., Path]:
    """Return a helper that writes a TOML document and returns its path."""

    def write(text: str, path: Path | None = None) -> Path:
        target = Path(path) if path is not None else tmp_path / "config.toml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    return write


@pytest.fixture
def make_settings(data_dir: Path) -> Callable[..., Settings]:
    """Return a factory for ``Settings`` rooted in the temporary data directory."""

    def factory(**overrides: Any) -> Settings:
        return Settings(data_dir=data_dir, **overrides)

    return factory


@pytest.fixture
def make_manager(data_dir: Path) -> Callable[..., SettingsManager]:
    """Return a factory for ``SettingsManager`` that uses the temporary data directory."""

    def factory(
        config_file: Path | None = None,
        environ: Mapping[str, str] | None = None,
        cli_overrides: Mapping[str, Any] | None = None,
    ) -> SettingsManager:
        merged = {"DA_DATA_DIR": str(data_dir)}
        merged.update(environ or {})
        return SettingsManager(config_file=config_file, environ=merged, cli_overrides=cli_overrides)

    return factory


@pytest.fixture
def storage(data_dir: Path) -> Iterator[Storage]:
    """Open a migrated database inside ``tmp_path`` and close it after the test."""
    opened = Storage.open(data_dir)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def api_settings(data_dir: Path) -> Settings:
    """Return settings with a token and one workspace inside ``tmp_path``."""
    workspace = data_dir / "work"
    workspace.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        api_token="test-token-not-real",
        workspaces={"work": str(workspace)},
        hook_urls=[],
    )


@pytest.fixture
def services(api_settings: Settings) -> Iterator[Services]:
    """Open the service layer against a temporary database."""
    opened = Services.open(api_settings.data_dir, api_settings)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def runtime(api_settings: Settings, data_dir: Path) -> Iterator[Runtime]:
    """Open a full runtime (queue, uploads, cache) without starting workers."""
    from dataclasses import replace

    settings = replace(
        api_settings,
        workers=1,
        job_backoff_base_s=0.01,
        job_backoff_max_s=0.02,
        job_lease_s=5,
        scheduler_interval_s=1.0,
        stream_keepalive_s=0.2,
        # Approval flows are exercised explicitly in the safety tests; the rest of
        # the suite would otherwise stop at every mutating tool call.
        require_approval=[],
        assistant_limits={},
    )
    recorder = configure_recorder(data_dir, meta={"component": "test"})
    opened = Runtime.open(data_dir, lambda: settings, recorder)
    try:
        yield opened
    finally:
        opened.close()
        recorder.close()
        reset_recorder()


@pytest.fixture
def app(runtime: Runtime) -> Application:
    """Build the API application in process over the test runtime."""
    settings = runtime.settings_provider()
    return Application(
        runtime.services,
        settings,
        build_router(runtime.services, settings),
        recorder=runtime.recorder,
        runtime=runtime,
        settings_provider=runtime.settings_provider,
    )
