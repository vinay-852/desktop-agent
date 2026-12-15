"""The ``api`` command group."""

from __future__ import annotations

from pathlib import Path

import pytest

from desktop_assistant.cli import main


def test_api_token_prints_a_usable_token(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DA_API_TOKEN", raising=False)
    code = main(["api", "token"])
    captured = capsys.readouterr()
    assert code == 0
    token = captured.out.strip()
    assert len(token) >= 32
    assert " " not in token
    assert "DA_API_TOKEN" in captured.err


def test_api_routes_lists_the_surface(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    code = main(["--data-dir", str(data_dir), "api", "routes"])
    out = capsys.readouterr().out
    assert code == 0
    assert "GET     /api/v1/tasks" in out
    assert "POST    /api/v1/calendar" in out
    assert "GET     /api/openapi.json" in out


def test_api_serve_refuses_without_a_token(
    capsys: pytest.CaptureFixture[str], data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DA_API_TOKEN", raising=False)
    code = main(["--data-dir", str(data_dir), "api", "serve"])
    captured = capsys.readouterr()
    assert code == 2
    assert "DA_API_TOKEN" in captured.err


def test_api_serve_rejects_an_impossible_port(
    capsys: pytest.CaptureFixture[str], data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DA_API_TOKEN", "test-token-not-real")
    code = main(["--data-dir", str(data_dir), "api", "serve", "--port", "70000"])
    captured = capsys.readouterr()
    assert code == 2
    assert "65535" in captured.err
