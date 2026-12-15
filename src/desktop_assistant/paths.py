"""Platform-aware locations for the assistant's local data."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from desktop_assistant.errors import ConfigError

DEFAULT_APP_NAME = "desktop-assistant"
_PRIVATE_DIR_MODE = 0o700


def default_data_dir() -> Path:
    """Return the platform default data directory for the assistant."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / DEFAULT_APP_NAME
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base / DEFAULT_APP_NAME
    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data_home) if xdg_data_home else Path.home() / ".local" / "share"
    return base / DEFAULT_APP_NAME


def resolve_data_dir(configured: str | Path | None) -> Path:
    """Return the absolute, normalised data directory without creating it."""
    text = str(configured).strip() if configured is not None else ""
    if not text:
        return Path(os.path.normpath(default_data_dir().absolute()))
    expanded = Path(os.path.expandvars(text)).expanduser()
    return Path(os.path.normpath(expanded.absolute()))


def ensure_data_dir(path: Path) -> Path:
    """Create the data directory if needed and make it private to the current user."""
    path = Path(path)
    if path.exists() and not path.is_dir():
        raise ConfigError([f"data directory {path} exists but is not a directory"])
    try:
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(_PRIVATE_DIR_MODE)
    except OSError as exc:
        raise ConfigError([f"cannot prepare data directory {path}: {exc.strerror or exc}"]) from exc
    if not os.access(path, os.W_OK):
        raise ConfigError([f"data directory {path} is not writable"])
    return path


def observability_root(data_dir: Path) -> Path:
    """Return the directory holding local observability records."""
    return Path(data_dir) / "observability"


def runs_dir(data_dir: Path) -> Path:
    """Return the directory holding one subdirectory per recorded run."""
    return observability_root(data_dir) / "runs"


def logs_dir(data_dir: Path) -> Path:
    """Return the directory holding the rotating file log."""
    return Path(data_dir) / "logs"
