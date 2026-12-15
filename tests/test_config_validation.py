"""Tests for aggregate validation, coercion and secret handling in the settings."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from desktop_assistant.config import SettingsManager, validate_all
from desktop_assistant.config import sources as config_sources
from desktop_assistant.config.schema import Settings
from desktop_assistant.config.sources import read_toml_file
from desktop_assistant.errors import ConfigError, MissingSecretError


def test_every_bad_value_is_reported_in_one_error(
    make_manager: Callable[..., SettingsManager],
) -> None:
    with pytest.raises(ConfigError) as excinfo:
        make_manager(
            environ={
                "DA_LOG_LEVEL": "bogus",
                "DA_LOG_ROTATE_BYTES": "many",
                "DA_OBSERVABILITY_RETENTION_DAYS": "-5",
            }
        )

    problems = excinfo.value.problems
    assert len(problems) == 3
    assert any("log_level from environment (DA_LOG_LEVEL)" in problem for problem in problems)
    assert any(
        "log_rotate_bytes from environment (DA_LOG_ROTATE_BYTES)" in problem for problem in problems
    )
    assert any(
        "observability_retention_days from environment (DA_OBSERVABILITY_RETENTION_DAYS)" in problem
        for problem in problems
    )


def test_a_bad_file_value_names_the_layer_as_its_source(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "bogus"\n')

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    assert "log_level from config file:" in str(excinfo.value)


def test_an_unknown_file_key_suggests_the_close_match(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_levle = "DEBUG"\n')

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    message = str(excinfo.value)
    assert "log_levle" in message
    assert "did you mean 'log_level'?" in message


def test_an_unknown_file_key_without_a_near_miss_gets_no_suggestion(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config("zzzzzzzzzz = 1\n")

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    assert "did you mean" not in str(excinfo.value)


def test_data_dir_in_a_config_file_is_rejected_with_a_hint(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path], tmp_path: Path
) -> None:
    path = write_config(f'data_dir = "{tmp_path / "elsewhere"}"\n')

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    assert "DA_DATA_DIR or --data-dir" in str(excinfo.value)


def test_llm_api_key_in_a_config_file_is_rejected_without_echoing_the_value(
    make_manager: Callable[..., SettingsManager],
    write_config: Callable[..., Path],
    dummy_key: str,
) -> None:
    path = write_config(f'llm_api_key = "{dummy_key}"\n')

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    message = str(excinfo.value)
    assert "DA_LLM_API_KEY" in message
    assert dummy_key not in message


def test_invalid_toml_syntax_reports_the_file_path(
    make_manager: Callable[..., SettingsManager], write_config: Callable[..., Path]
) -> None:
    path = write_config("log_level = \n")

    with pytest.raises(ConfigError) as excinfo:
        make_manager(config_file=path)

    message = str(excinfo.value)
    assert str(path) in message
    assert "not valid TOML" in message


def test_a_toml_document_that_is_not_a_table_is_rejected(
    monkeypatch: pytest.MonkeyPatch, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n')
    monkeypatch.setattr(config_sources.tomllib, "load", lambda handle: ["not", "a", "table"])

    with pytest.raises(ConfigError) as excinfo:
        read_toml_file(path)

    assert "must contain a TOML table" in str(excinfo.value)


@pytest.mark.parametrize(
    ("raw", "expected"), [("true", True), ("false", False), ("1", True), ("0", False)]
)
def test_observability_enabled_coerces_environment_text(
    make_manager: Callable[..., SettingsManager], raw: str, expected: bool
) -> None:
    manager = make_manager(environ={"DA_OBSERVABILITY_ENABLED": raw})

    assert manager.settings.observability_enabled is expected


def test_log_level_from_the_environment_is_uppercased(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager(environ={"DA_LOG_LEVEL": "debug"})

    assert manager.settings.log_level == "DEBUG"


def test_a_bool_is_rejected_where_an_integer_is_expected() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_all({"log_rotate_bytes": True})

    assert "log_rotate_bytes: expected an integer" in str(excinfo.value)


def test_a_fractional_float_is_rejected_where_an_integer_is_expected() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_all({"log_rotate_bytes": 1.5})

    assert "log_rotate_bytes: expected an integer" in str(excinfo.value)


def test_negative_retention_is_rejected() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_all({"observability_retention_days": -1})

    assert "observability_retention_days: expected an integer of at least 1" in str(excinfo.value)


def test_as_dict_redacts_the_api_key(
    make_settings: Callable[..., Settings], dummy_key: str
) -> None:
    settings = make_settings(llm_api_key=dummy_key)

    dumped = settings.as_dict()

    assert dumped["llm_api_key"] == "***"
    assert dummy_key not in json.dumps(dumped, default=str)


def test_as_dict_can_show_the_api_key(
    make_settings: Callable[..., Settings], dummy_key: str
) -> None:
    settings = make_settings(llm_api_key=dummy_key)

    assert settings.as_dict(redact=False)["llm_api_key"] == dummy_key


def test_as_dict_renders_the_data_dir_as_a_string(
    make_settings: Callable[..., Settings], data_dir: Path
) -> None:
    assert make_settings().as_dict()["data_dir"] == str(data_dir)


def test_require_llm_api_key_names_the_environment_variable(
    make_manager: Callable[..., SettingsManager],
) -> None:
    manager = make_manager()

    with pytest.raises(MissingSecretError) as excinfo:
        manager.require_llm_api_key()

    assert "DA_LLM_API_KEY" in str(excinfo.value)


def test_require_llm_api_key_returns_the_configured_key(
    make_manager: Callable[..., SettingsManager], dummy_key: str
) -> None:
    manager = make_manager(environ={"DA_LLM_API_KEY": dummy_key})

    assert manager.require_llm_api_key() == dummy_key
