"""The ``models`` command group and ``chat``."""

from __future__ import annotations

from pathlib import Path

import pytest

from desktop_assistant.cli import main


def test_models_add_list_and_providers(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    code = main(
        [
            "--data-dir",
            str(data_dir),
            "models",
            "add",
            "primary",
            "--provider",
            "openai",
            "--model-id",
            "gpt-test",
            "--input-price",
            "1",
            "--output-price",
            "2",
        ]
    )
    assert code == 0
    assert "added primary" in capsys.readouterr().out

    code = main(["--data-dir", str(data_dir), "models", "list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "primary" in out and "gpt-test" in out and "$1.00/M" in out

    code = main(["--data-dir", str(data_dir), "models", "providers"])
    out = capsys.readouterr().out
    assert code == 0
    assert "openai" in out and "DA_OPENAI_API_KEY" in out


def test_models_default_requires_a_key(
    capsys: pytest.CaptureFixture[str], data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(
        [
            "--data-dir",
            str(data_dir),
            "models",
            "add",
            "primary",
            "--provider",
            "openai",
            "--model-id",
            "gpt-test",
        ]
    )
    capsys.readouterr()
    monkeypatch.delenv("DA_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DA_LLM_API_KEY", raising=False)
    code = main(["--data-dir", str(data_dir), "models", "default", "primary"])
    captured = capsys.readouterr()
    assert code == 2
    assert "no API key" in captured.err


def test_models_default_unknown_is_reported(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code = main(["--data-dir", str(data_dir), "models", "default", "nope"])
    assert code == 1
    assert "does not exist" in capsys.readouterr().err


def test_models_costs_on_an_empty_log(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    code = main(["--data-dir", str(data_dir), "models", "costs"])
    out = capsys.readouterr().out
    assert code == 0
    assert "total: $0.000000" in out


def test_chat_without_a_default_model_explains_itself(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code = main(["--data-dir", str(data_dir), "chat", "hello"])
    captured = capsys.readouterr()
    assert code == 1
    assert "no default model" in captured.err
