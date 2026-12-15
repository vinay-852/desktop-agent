"""The ``jobs`` command group."""

from __future__ import annotations

from pathlib import Path

import pytest

from desktop_assistant.cli import main
from desktop_assistant.runtime import Runtime


def test_jobs_stats_and_list(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    with Runtime.open(data_dir, lambda: _settings(data_dir)) as runtime:
        runtime.queue.enqueue("reminder", {"text": "x"})
    code = main(["--data-dir", str(data_dir), "jobs", "stats"])
    out = capsys.readouterr().out
    assert code == 0
    assert "total: 1" in out and "queued" in out

    code = main(["--data-dir", str(data_dir), "jobs", "list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "reminder" in out


def test_jobs_retry_and_cancel(capsys: pytest.CaptureFixture[str], data_dir: Path) -> None:
    with Runtime.open(data_dir, lambda: _settings(data_dir)) as runtime:
        job = runtime.queue.enqueue("reminder", {"text": "x"})
    code = main(["--data-dir", str(data_dir), "jobs", "cancel", job.id])
    out = capsys.readouterr().out
    assert code == 0
    assert "cancel requested" in out

    code = main(["--data-dir", str(data_dir), "jobs", "retry", job.id])
    out = capsys.readouterr().out
    assert code == 0
    assert "requeued" in out


def test_jobs_run_stops_on_interrupt(
    capsys: pytest.CaptureFixture[str], data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("desktop_assistant.cli.time.sleep", interrupt)
    code = main(["--data-dir", str(data_dir), "jobs", "run"])
    out = capsys.readouterr().out
    assert code == 0
    assert "workers" in out


def _settings(data_dir: Path):
    from desktop_assistant.config import Settings

    return Settings(data_dir=data_dir, workspaces={"work": str(data_dir / "work")})
