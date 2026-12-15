"""Tests that no command opens a network connection.

The mock server listens on the loopback interface and records every request it
receives. Pointing ``DA_LLM_BASE_URL`` at it gives any accidental call an obvious
destination, so an empty hit list is evidence that none was made.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest

from desktop_assistant.cli import main
from support.mocks import MockServer

COMMANDS: tuple[list[str], ...] = (
    ["demo"],
    ["config", "show"],
    ["config", "check"],
    ["db", "status"],
    ["db", "migrate"],
    ["db", "search", "anything"],
    ["db", "retention"],
    ["jobs", "stats"],
    ["jobs", "list"],
    ["doctor"],
)


def _run_all(data_dir: Path) -> list[int]:
    """Run every command against the temporary data directory."""
    return [main([*argv, "--data-dir", str(data_dir)]) for argv in COMMANDS]


def test_the_commands_make_no_requests(
    mock_server: MockServer,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DA_LLM_BASE_URL", mock_server.url)

    codes = _run_all(data_dir)

    capsys.readouterr()
    assert codes == [0] * len(COMMANDS)
    assert mock_server.requests == []


def test_the_commands_work_when_connecting_is_forbidden(
    mock_server: MockServer,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DA_LLM_BASE_URL", mock_server.url)

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("network access is not allowed")

    monkeypatch.setattr(socket.socket, "connect", refuse)

    codes = _run_all(data_dir)

    capsys.readouterr()
    assert codes == [0] * len(COMMANDS)
    assert mock_server.requests == []
