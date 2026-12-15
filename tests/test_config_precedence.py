"""Tests for the configuration layer precedence and the config file search order."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from desktop_assistant.config import SettingsManager
from desktop_assistant.errors import ConfigError


def test_defaults_apply_when_no_layer_sets_a_value(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager()

    assert manager.settings.log_level == "INFO"
    assert manager.settings.log_format == "text"
    assert manager.origins["log_level"] == "defaults"


def test_the_config_file_beats_the_defaults(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "WARNING"\n')

    manager = make_manager(config_file=path)

    assert manager.settings.log_level == "WARNING"
    assert manager.origins["log_level"] == "config file"


def test_the_environment_beats_the_config_file(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "WARNING"\n')

    manager = make_manager(config_file=path, environ={"DA_LOG_LEVEL": "ERROR"})

    assert manager.settings.log_level == "ERROR"


def test_the_command_line_beats_the_environment(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager(
        environ={"DA_LOG_LEVEL": "ERROR"}, cli_overrides={"log_level": "CRITICAL"}
    )

    assert manager.settings.log_level == "CRITICAL"


def test_origin_labels_name_the_layer_that_supplied_each_value(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_format = "json"\n')

    manager = make_manager(
        config_file=path,
        environ={"DA_LOG_LEVEL": "debug"},
        cli_overrides={"log_backup_count": "1"},
    )

    assert manager.origins["observability_retention_days"] == "defaults"
    assert manager.origins["log_format"] == "config file"
    assert manager.origins["log_level"] == "environment (DA_LOG_LEVEL)"
    assert manager.origins["log_backup_count"] == "command line"


def test_an_explicit_config_file_wins_over_da_config(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path], tmp_path: Path
) -> None:
    explicit = write_config('log_level = "ERROR"\n', tmp_path / "explicit.toml")
    from_env = write_config('log_level = "DEBUG"\n', tmp_path / "from-env.toml")

    manager = make_manager(config_file=explicit, environ={"DA_CONFIG": str(from_env)})

    assert manager.config_file == explicit
    assert manager.settings.log_level == "ERROR"


def test_da_config_is_used_when_no_flag_is_given(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path], tmp_path: Path
) -> None:
    from_env = write_config('log_level = "DEBUG"\n', tmp_path / "from-env.toml")

    manager = make_manager(environ={"DA_CONFIG": str(from_env)})

    assert manager.config_file == from_env
    assert manager.settings.log_level == "DEBUG"


def test_da_config_beats_the_data_dir_candidate(
    make_manager: Callable[..., SettingsManager],
    write_config: Callable[..., Path],
    data_dir: Path,
    tmp_path: Path,
) -> None:
    write_config('log_level = "WARNING"\n', data_dir / "config.toml")
    from_env = write_config('log_level = "DEBUG"\n', tmp_path / "from-env.toml")

    manager = make_manager(environ={"DA_CONFIG": str(from_env)})

    assert manager.settings.log_level == "DEBUG"


def test_the_data_dir_candidate_is_found_without_a_flag(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path], data_dir: Path
) -> None:
    path = write_config('log_level = "WARNING"\n', data_dir / "config.toml")

    manager = make_manager()

    assert manager.config_file == path
    assert manager.settings.log_level == "WARNING"


def test_the_data_dir_candidate_beats_the_project_candidate(
    make_manager: Callable[..., SettingsManager],
    write_config: Callable[..., Path],
    data_dir: Path,
    tmp_path: Path,
) -> None:
    from_data_dir = write_config('log_level = "WARNING"\n', data_dir / "config.toml")
    write_config('log_level = "DEBUG"\n', tmp_path / "config" / "config.toml")

    manager = make_manager()

    assert manager.config_file == from_data_dir
    assert manager.settings.log_level == "WARNING"


def test_the_project_candidate_is_used_as_the_last_resort(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path], tmp_path: Path
) -> None:
    path = write_config('log_level = "DEBUG"\n', tmp_path / "config" / "config.toml")

    manager = make_manager()

    assert manager.config_file == path
    assert manager.settings.log_level == "DEBUG"


def test_no_config_file_leaves_the_setting_unset(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager()

    assert manager.config_file is None
    assert manager.config_candidates()[0].name == "config.toml"


def test_an_explicit_config_file_that_does_not_exist_is_reported(
    make_manager: Callable[..., SettingsManager], tmp_path: Path
) -> None:
    missing = tmp_path / "nope.toml"

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=missing)

    assert str(missing) in str(excinfo.value)
    assert "does not exist" in str(excinfo.value)


def test_a_da_config_file_that_does_not_exist_is_reported(
    make_manager: Callable[..., SettingsManager], tmp_path: Path
) -> None:
    missing = tmp_path / "nope.toml"

    with pytest.raises(ConfigError) as excinfo:
        make_manager(environ={"DA_CONFIG": str(missing)})

    assert str(missing) in str(excinfo.value)
    assert "DA_CONFIG" in str(excinfo.value)


def test_an_empty_environment_value_counts_as_unset(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager(environ={"DA_LOG_LEVEL": "", "DA_LOG_FORMAT": "   "})

    assert manager.settings.log_level == "INFO"
    assert manager.settings.log_format == "text"
    assert manager.origins["log_level"] == "defaults"
