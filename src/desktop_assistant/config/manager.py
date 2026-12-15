"""Layered settings loading, live reload and process-wide settings access."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from desktop_assistant.config.schema import (
    CONFIG_FILE_SETTINGS,
    RELOAD_SAFE,
    RESTART_REQUIRED,
    Settings,
)
from desktop_assistant.config.sources import (
    ENV_PREFIX,
    SOURCE_DEFAULTS,
    LayeredResult,
    config_file_candidates,
    find_config_file,
    load_layers,
)
from desktop_assistant.config.validation import unknown_key_problem, validate_all
from desktop_assistant.errors import ConfigError, MissingSecretError
from desktop_assistant.paths import resolve_data_dir

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReloadResult:
    """Outcome of a settings reload."""

    changed: dict[str, tuple[Any, Any]]
    requires_restart: tuple[str, ...]
    problems: tuple[str, ...]

    @property
    def applied(self) -> bool:
        """True when at least one live setting was applied and nothing failed."""
        return not self.problems and any(name in RELOAD_SAFE for name in self.changed)


_NOT_FILE_SETTING_HINTS: dict[str, str] = {
    "data_dir": "choose it with DA_DATA_DIR or --data-dir",
    "llm_api_key": "secrets are read from the environment only (DA_LLM_API_KEY)",
    "api_token": "secrets are read from the environment only (DA_API_TOKEN)",
}


def _file_key_problem(name: str, source: str, valid_names: Collection[str]) -> str:
    """Explain a config-file key that is not a file setting, or suggest a real one."""
    if name in Settings.field_names() and name not in CONFIG_FILE_SETTINGS:
        hint = _NOT_FILE_SETTING_HINTS.get(name, "set it with DA_<NAME> or a CLI flag")
        return f"{name!r} cannot be set in {source}: {hint}"
    return unknown_key_problem(name, source, valid_names)


class SettingsManager:
    """Resolve the configuration layers and apply live-safe changes on reload."""

    def __init__(
        self,
        config_file: Path | None = None,
        environ: Mapping[str, str] | None = None,
        cli_overrides: Mapping[str, Any] | None = None,
    ) -> None:
        """Load and validate the settings, raising ConfigError for any problem."""
        self._lock = threading.RLock()
        self._explicit_config_file = Path(config_file) if config_file else None
        self._environ: dict[str, str] = dict(os.environ) if environ is None else dict(environ)
        self._cli_overrides: dict[str, Any] = dict(cli_overrides or {})
        self._subscribers: list[Callable[[ReloadResult], None]] = []
        self._settings, self._origins, self._config_file = self._load()

    @property
    def settings(self) -> Settings:
        """The settings currently in effect."""
        with self._lock:
            return self._settings

    @property
    def origins(self) -> Mapping[str, str]:
        """The layer that supplied each setting, for example ``environment (DA_LOG_LEVEL)``."""
        with self._lock:
            return MappingProxyType(dict(self._origins))

    @property
    def config_file(self) -> Path | None:
        """The config file in use, or None when no config file exists yet."""
        with self._lock:
            return self._config_file

    @property
    def data_dir(self) -> Path:
        """The data directory in effect."""
        return self.settings.data_dir

    def config_candidates(self) -> tuple[Path, ...]:
        """Paths to poll: the resolved config file, or the search candidates while none exists."""
        with self._lock:
            if self._config_file is not None:
                return (self._config_file,)
            return config_file_candidates(self._settings.data_dir)

    def reload(self) -> ReloadResult:
        """Re-read every layer and apply the changes that can be applied live.

        Only ``RELOAD_SAFE`` fields reach the running settings. Fields listed in
        ``RESTART_REQUIRED`` that changed are reported in ``requires_restart`` and keep their
        current value; any other changed field is reported and takes effect on restart.
        """
        with self._lock:
            current = self._settings
            try:
                settings, origins, config_file = self._load()
            except ConfigError as exc:
                result = ReloadResult(changed={}, requires_restart=(), problems=tuple(exc.problems))
            else:
                changed = {
                    name: (getattr(current, name), getattr(settings, name))
                    for name in Settings.field_names()
                    if getattr(current, name) != getattr(settings, name)
                }
                live = {name: getattr(settings, name) for name in RELOAD_SAFE if name in changed}
                if live:
                    self._settings = replace(current, **live)
                self._origins = origins
                self._config_file = config_file
                restart = tuple(sorted(n for n in changed if n in RESTART_REQUIRED))
                result = ReloadResult(changed=changed, requires_restart=restart, problems=())
            subscribers = list(self._subscribers)
        self._notify(subscribers, result)
        return result

    def subscribe(self, callback: Callable[[ReloadResult], None]) -> None:
        """Register a callback that receives every reload result, successful or not."""
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def require_llm_api_key(self) -> str:
        """Return the configured LLM API key or explain how to provide one."""
        key = self.settings.llm_api_key
        if not key:
            raise MissingSecretError(
                "llm_api_key is not configured: set the DA_LLM_API_KEY environment variable "
                "(for example in .env) before using LLM features"
            )
        return key

    def set_cli_overrides(self, overrides: Mapping[str, Any]) -> None:
        """Replace the command line overrides used by the next reload."""
        with self._lock:
            self._cli_overrides = dict(overrides)

    def _load(self) -> tuple[Settings, dict[str, str], Path | None]:
        data_dir = self._resolve_data_dir()
        config_file = find_config_file(self._explicit_config_file, self._environ, data_dir)
        layered = load_layers(config_file, self._environ, self._cli_overrides)
        settings = self._build_settings(layered, data_dir, config_file)
        origins = {
            name: layered.origins.get(name, SOURCE_DEFAULTS) for name in Settings.field_names()
        }
        return settings, origins, config_file

    def _resolve_data_dir(self) -> Path:
        raw = self._cli_overrides.get("data_dir") or self._environ.get(f"{ENV_PREFIX}DATA_DIR")
        return resolve_data_dir(raw if raw else None)

    def _build_settings(
        self, layered: LayeredResult, data_dir: Path, config_file: Path | None
    ) -> Settings:
        values = {**layered.values, "data_dir": data_dir}
        problems = [
            _file_key_problem(name, str(config_file), CONFIG_FILE_SETTINGS)
            for name in layered.unknown_keys
        ]
        validated: dict[str, Any] = {}
        try:
            validated = validate_all(values, layered.origins)
        except ConfigError as exc:
            problems.extend(exc.problems)
        if problems:
            raise ConfigError(problems)
        # A default workspace inside the data directory means file access works out of
        # the box without granting the assistant anything outside its own folder.
        validated.setdefault("workspaces", {"workspace": str(Path(data_dir) / "workspace")})
        return Settings(**validated)

    @staticmethod
    def _notify(subscribers: list[Callable[[ReloadResult], None]], result: ReloadResult) -> None:
        for callback in subscribers:
            try:
                callback(result)
            except Exception:
                logger.exception("settings reload subscriber failed")


_settings_manager: SettingsManager | None = None
_manager_lock = threading.Lock()


def configure_settings_manager(
    config_file: Path | None = None,
    environ: Mapping[str, str] | None = None,
    cli_overrides: Mapping[str, Any] | None = None,
) -> SettingsManager:
    """Replace the process-wide settings manager and return it."""
    global _settings_manager
    manager = SettingsManager(config_file=config_file, environ=environ, cli_overrides=cli_overrides)
    with _manager_lock:
        _settings_manager = manager
    return manager


def get_settings_manager() -> SettingsManager:
    """Return the process-wide settings manager, creating it from the environment on first use."""
    global _settings_manager
    with _manager_lock:
        if _settings_manager is None:
            _settings_manager = SettingsManager()
        return _settings_manager


def reset_settings_manager() -> None:
    """Drop the process-wide settings manager so the next access loads from the environment."""
    global _settings_manager
    with _manager_lock:
        _settings_manager = None
