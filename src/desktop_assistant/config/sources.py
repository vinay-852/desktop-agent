"""Resolution of the configuration layers: TOML file, environment and CLI."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from desktop_assistant.config.schema import CONFIG_FILE_SETTINGS, Settings
from desktop_assistant.errors import ConfigError

ENV_PREFIX = "DA_"
CONFIG_ENV_VAR = f"{ENV_PREFIX}CONFIG"
CONFIG_FILE_NAME = "config.toml"

SOURCE_DEFAULTS = "defaults"
SOURCE_FILE = "config file"
SOURCE_ENV = "environment"
SOURCE_CLI = "command line"


@dataclass(frozen=True)
class LayeredResult:
    """Values collected from the explicit layers, with the origin of each winner."""

    values: dict[str, Any]
    origins: dict[str, str]
    config_file: Path | None
    unknown_keys: list[str]


def config_file_candidates(data_dir: Path) -> tuple[Path, ...]:
    """Return the implicit config file locations, highest priority first."""
    return (
        Path(data_dir) / CONFIG_FILE_NAME,
        Path.cwd() / "config" / CONFIG_FILE_NAME,
    )


def find_config_file(
    explicit: Path | None, environ: Mapping[str, str], data_dir: Path
) -> Path | None:
    """Locate the config file, following the documented search order."""
    if explicit is not None:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError([f"config file {path} does not exist"])
        return path
    from_environment = environ.get(CONFIG_ENV_VAR, "").strip()
    if from_environment:
        path = Path(from_environment).expanduser()
        if not path.is_file():
            raise ConfigError([f"config file {path} from {CONFIG_ENV_VAR} does not exist"])
        return path
    return next(
        (candidate for candidate in config_file_candidates(data_dir) if candidate.is_file()),
        None,
    )


def read_toml_file(path: Path) -> dict[str, Any]:
    """Read a TOML document, turning read and parse failures into ConfigError."""
    try:
        with Path(path).open("rb") as handle:
            document = tomllib.load(handle)
    except FileNotFoundError as exc:
        raise ConfigError([f"config file {path} does not exist"]) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError([f"config file {path} is not valid TOML: {exc}"]) from exc
    except OSError as exc:
        raise ConfigError([f"cannot read config file {path}: {exc.strerror or exc}"]) from exc
    if not isinstance(document, dict):
        raise ConfigError([f"config file {path} must contain a TOML table"])
    return document


def read_env(environ: Mapping[str, str]) -> dict[str, Any]:
    """Return settings supplied as ``DA_<FIELD>`` variables; empty values count as unset."""
    values: dict[str, Any] = {}
    for name in Settings.field_names():
        raw = environ.get(f"{ENV_PREFIX}{name.upper()}")
        if raw is not None and raw.strip():
            values[name] = raw
    return values


def load_layers(
    config_file: Path | None,
    environ: Mapping[str, str],
    cli_overrides: Mapping[str, Any],
) -> LayeredResult:
    """Merge the file, environment and CLI layers, lowest precedence first."""
    values: dict[str, Any] = {}
    origins: dict[str, str] = {}
    unknown_keys: list[str] = []
    field_names = Settings.field_names()

    if config_file is not None:
        for name, raw in read_toml_file(config_file).items():
            if name in CONFIG_FILE_SETTINGS:
                values[name] = raw
                origins[name] = SOURCE_FILE
            else:
                unknown_keys.append(name)

    for name, raw in read_env(environ).items():
        values[name] = raw
        origins[name] = f"{SOURCE_ENV} ({ENV_PREFIX}{name.upper()})"

    for name, raw in cli_overrides.items():
        if name in field_names:
            values[name] = raw
            origins[name] = SOURCE_CLI

    return LayeredResult(
        values=values,
        origins=origins,
        config_file=config_file,
        unknown_keys=unknown_keys,
    )
