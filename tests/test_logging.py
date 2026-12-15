"""Tests for the dual-sink logging set-up: JSON file log, console format and redaction."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from desktop_assistant.config.schema import Settings
from desktop_assistant.logging_setup import configure_logging, get_logger


def _file_records(data_dir: Path) -> list[dict[str, Any]]:
    """Return the parsed JSON lines of the file log."""
    text = (data_dir / "logs" / "app.log").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _file_text(data_dir: Path) -> str:
    """Return the raw text of the file log."""
    return (data_dir / "logs" / "app.log").read_text(encoding="utf-8")


def test_the_file_log_is_json_lines_with_the_run_id(
    make_settings: Callable[..., Settings], data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(make_settings(), run_id="run-abc")

    get_logger().info("hello")

    records = _file_records(data_dir)
    assert len(records) == 1
    assert {"ts", "level", "logger", "message", "run_id"} <= set(records[0])
    assert records[0]["message"] == "hello"
    assert records[0]["level"] == "INFO"
    assert records[0]["logger"] == "desktop_assistant"
    assert records[0]["run_id"] == "run-abc"
    assert records[0]["ts"].endswith("Z")


def test_a_registered_secret_is_scrubbed_from_both_sinks(
    make_settings: Callable[..., Settings],
    data_dir: Path,
    dummy_key: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(make_settings(llm_api_key=dummy_key), run_id="run-secret")
    log = get_logger()

    log.info("key is %s", dummy_key)
    log.info("explicit extra", extra={"api_key": dummy_key})

    console = capsys.readouterr().err
    assert dummy_key not in console
    assert dummy_key not in _file_text(data_dir)
    assert "key is ***" in console
    assert "***" in _file_text(data_dir)


def test_the_info_level_drops_debug_records_from_both_sinks(
    make_settings: Callable[..., Settings], data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(make_settings(log_level="INFO"))

    get_logger().debug("hidden detail")

    console = capsys.readouterr().err
    assert console == ""
    assert "hidden detail" not in _file_text(data_dir)


def test_the_debug_level_includes_debug_records_in_both_sinks(
    make_settings: Callable[..., Settings], data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(make_settings(log_level="DEBUG"))

    get_logger().debug("visible detail")

    console = capsys.readouterr().err
    assert "visible detail" in console
    assert "visible detail" in _file_text(data_dir)


def test_configure_logging_is_idempotent(make_settings: Callable[..., Settings]) -> None:
    configure_logging(make_settings())
    configure_logging(make_settings(log_level="DEBUG"))

    logger = get_logger()
    assert len(logger.handlers) == 2
    assert logger.propagate is False


def test_the_json_format_makes_the_console_line_parseable(
    make_settings: Callable[..., Settings], capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(make_settings(log_format="json"), run_id="run-json")

    get_logger().info("json please")

    payload = json.loads(capsys.readouterr().err.strip())
    assert payload["message"] == "json please"
    assert payload["run_id"] == "run-json"


def test_the_text_format_renders_extras_as_key_value_pairs(
    make_settings: Callable[..., Settings], capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(make_settings(log_format="text"))

    get_logger().info("with extras", extra={"steps": 3})

    console = capsys.readouterr().err
    assert "with extras steps=3" in console
