"""Layered configuration: settings schema, sources, validation, manager and watcher."""

from __future__ import annotations

from desktop_assistant.config.manager import (
    ReloadResult,
    SettingsManager,
    configure_settings_manager,
    get_settings_manager,
    reset_settings_manager,
)
from desktop_assistant.config.schema import (
    CONFIG_FILE_SETTINGS,
    RELOAD_SAFE,
    RESTART_REQUIRED,
    SECRET_SETTINGS,
    Settings,
)
from desktop_assistant.config.sources import (
    ENV_PREFIX,
    SOURCE_CLI,
    SOURCE_DEFAULTS,
    SOURCE_ENV,
    SOURCE_FILE,
    LayeredResult,
    find_config_file,
    load_layers,
    read_env,
    read_toml_file,
)
from desktop_assistant.config.validation import validate_all
from desktop_assistant.config.watcher import SettingsWatcher
from desktop_assistant.errors import ConfigError, MissingSecretError

__all__ = [
    "CONFIG_FILE_SETTINGS",
    "ENV_PREFIX",
    "RELOAD_SAFE",
    "RESTART_REQUIRED",
    "SECRET_SETTINGS",
    "SOURCE_CLI",
    "SOURCE_DEFAULTS",
    "SOURCE_ENV",
    "SOURCE_FILE",
    "ConfigError",
    "LayeredResult",
    "MissingSecretError",
    "ReloadResult",
    "Settings",
    "SettingsManager",
    "SettingsWatcher",
    "configure_settings_manager",
    "find_config_file",
    "get_settings_manager",
    "load_layers",
    "read_env",
    "read_toml_file",
    "reset_settings_manager",
    "validate_all",
]
