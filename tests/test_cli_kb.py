"""The ``kb`` command group."""

from __future__ import annotations

from pathlib import Path

import pytest

from desktop_assistant.cli import main


def write(data_dir: Path, name: str, text: str) -> None:
    directory = data_dir / "workspace"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text, encoding="utf-8")


def test_kb_index_status_and_search(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    code = main(["--data-dir", str(data_dir), "kb", "index", "workspace"])
    out = capsys.readouterr().out
    assert code == 0
    assert "indexed 1" in out

    code = main(["--data-dir", str(data_dir), "kb", "status"])
    out = capsys.readouterr().out
    assert code == 0
    assert "documents: 1" in out and "consistent: True" in out

    code = main(["--data-dir", str(data_dir), "kb", "search", "van booked"])
    out = capsys.readouterr().out
    assert code == 0
    assert "van.md" in out and "keyword" in out


def test_kb_evaluation(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    main(["--data-dir", str(data_dir), "kb", "index", "workspace"])
    capsys.readouterr()
    code = main(
        [
            "--data-dir",
            str(data_dir),
            "kb",
            "eval-add",
            "when is the van booked",
            "--path",
            "van.md",
        ]
    )
    assert code == 0
    capsys.readouterr()
    code = main(["--data-dir", str(data_dir), "kb", "eval"])
    out = capsys.readouterr().out
    assert code == 0
    assert "recall 1.000" in out and "MRR 1.000" in out

    code = main(["--data-dir", str(data_dir), "kb", "eval-runs"])
    assert code == 0
    assert "recall=1.000" in capsys.readouterr().out


def test_kb_ask_without_a_model_explains_itself(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    main(["--data-dir", str(data_dir), "kb", "index", "workspace"])
    capsys.readouterr()
    code = main(["--data-dir", str(data_dir), "kb", "ask", "when is the van booked?"])
    captured = capsys.readouterr()
    assert code == 1
    assert "no default model" in captured.err


def test_kb_rebuild(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    main(["--data-dir", str(data_dir), "kb", "index", "workspace"])
    capsys.readouterr()
    code = main(["--data-dir", str(data_dir), "kb", "rebuild", "workspace"])
    out = capsys.readouterr().out
    assert code == 0
    assert "rebuilt workspace" in out
