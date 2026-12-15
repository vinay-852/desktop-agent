"""Tests for the command line interface, called in-process through ``main()``."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest

from desktop_assistant import __version__
from desktop_assistant.cli import main
from desktop_assistant.config import ReloadResult
from desktop_assistant.config.schema import Settings

SOURCE_LABELS = ("defaults", "config file", "command line")


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    """Run one command in-process and return its code, stdout and stderr."""
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _show_json(capsys: pytest.CaptureFixture[str], *extra: str) -> dict[str, Any]:
    """Run ``config show --json`` and return the parsed payload."""
    code, out, err = _run(capsys, ["config", "show", "--json", *extra])
    assert code == 0, err
    return json.loads(out)


def _fake_git(monkeypatch: pytest.MonkeyPatch, *, returncode: int, stdout: str = "") -> None:
    """Replace ``subprocess.run`` so the doctor git check never touches a repository."""
    completed = subprocess.CompletedProcess(
        args=["git"], returncode=returncode, stdout=stdout, stderr=""
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: completed)


def test_config_show_prints_every_setting_with_a_source(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code, out, err = _run(capsys, ["config", "show", "--data-dir", str(data_dir)])

    assert code == 0, err
    rows = {parts[0]: " ".join(parts[2:]) for parts in (line.split() for line in out.splitlines())}
    assert set(rows) == set(Settings.field_names())
    assert set(rows.values()) <= set(SOURCE_LABELS) | {"environment (DA_DATA_DIR)"}
    assert rows["log_level"] == "defaults"
    assert rows["data_dir"] == "command line"


def test_config_show_redacts_the_api_key(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    dummy_key: str,
) -> None:
    monkeypatch.setenv("DA_LLM_API_KEY", dummy_key)

    code, out, err = _run(capsys, ["config", "show", "--data-dir", str(data_dir)])

    assert code == 0, err
    assert "llm_api_key" in out
    assert "***" in out
    assert dummy_key not in out


def test_config_show_json_exposes_the_resolved_layers(
    capsys: pytest.CaptureFixture[str], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "WARNING"\n')

    payload = _show_json(capsys, "--config", str(path), "--data-dir", str(data_dir))

    assert set(payload) == {"config_file", "data_dir", "settings", "origins"}
    assert payload["config_file"] == str(path)
    assert payload["data_dir"] == str(data_dir)
    assert payload["settings"]["log_level"] == "WARNING"
    assert payload["origins"]["log_level"] == "config file"


def test_config_check_accepts_a_good_file(
    capsys: pytest.CaptureFixture[str], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n')

    code, out, err = _run(
        capsys, ["config", "check", "--config", str(path), "--data-dir", str(data_dir)]
    )

    assert code == 0, err
    assert "configuration OK" in out
    assert str(path) in out


def test_config_check_reports_every_problem_and_creates_nothing(
    capsys: pytest.CaptureFixture[str], data_dir: Path, write_config: Callable[..., Path]
) -> None:
    path = write_config('log_levle = "DEBUG"\nzzzzzzzzzz = 1\n')

    code, _, err = _run(
        capsys, ["config", "check", "--config", str(path), "--data-dir", str(data_dir)]
    )

    assert code == 2
    assert "log_levle" in err
    assert "zzzzzzzzzz" in err
    assert not data_dir.exists()


def test_config_path_prints_the_resolved_path(
    capsys: pytest.CaptureFixture[str], write_config: Callable[..., Path]
) -> None:
    path = write_config('log_level = "INFO"\n')

    code, out, err = _run(capsys, ["config", "path", "--config", str(path)])

    assert code == 0, err
    assert out.strip() == str(path)


def test_config_path_reports_that_no_file_exists(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code, out, err = _run(capsys, ["config", "path", "--data-dir", str(data_dir)])

    assert code == 0, err
    assert out.startswith("none")


def test_set_overrides_a_setting_on_the_command_line(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    payload = _show_json(capsys, "--data-dir", str(data_dir), "--set", "log_level=debug")

    assert payload["settings"]["log_level"] == "DEBUG"
    assert payload["origins"]["log_level"] == "command line"


def test_set_without_a_value_returns_two(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = _run(capsys, ["config", "show", "--set", "log_level"])

    assert code == 2
    assert "KEY=VALUE" in err


def test_set_with_an_unknown_key_returns_two(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = _run(capsys, ["config", "show", "--set", "log_levle=debug"])

    assert code == 2
    assert "did you mean 'log_level'?" in err


def test_data_dir_flag_beats_the_environment_before_the_subcommand(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DA_DATA_DIR", str(tmp_path / "from-env"))

    code, out, err = _run(capsys, ["--data-dir", str(data_dir), "config", "show", "--json"])

    assert code == 0, err
    assert json.loads(out)["data_dir"] == str(data_dir)


def test_data_dir_flag_works_after_the_subcommand(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DA_DATA_DIR", str(tmp_path / "from-env"))

    payload = _show_json(capsys, "--data-dir", str(data_dir))

    assert payload["data_dir"] == str(data_dir)
    assert payload["origins"]["data_dir"] == "command line"


def test_doctor_passes_with_a_writable_data_dir(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    _fake_git(monkeypatch, returncode=1)

    code, out, err = _run(capsys, ["doctor", "--data-dir", str(data_dir)])

    assert code == 0, err
    assert f"data directory {data_dir}" in out
    assert "git hygiene" in out


def test_doctor_fails_with_an_invalid_config(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    write_config: Callable[..., Path],
) -> None:
    _fake_git(monkeypatch, returncode=1)
    path = write_config('log_levle = "DEBUG"\n')

    code, out, _ = _run(capsys, ["doctor", "--config", str(path), "--data-dir", str(data_dir)])

    assert code == 1
    assert "FAIL configuration" in out
    assert "log_levle" in out


def test_doctor_fails_when_git_tracks_the_data_directory(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    _fake_git(monkeypatch, returncode=0, stdout="data\n")

    code, out, _ = _run(capsys, ["doctor", "--data-dir", str(data_dir)])

    assert code == 1
    assert "FAIL git hygiene" in out
    assert "tracked by git: data" in out


def test_doctor_skips_git_when_it_is_not_installed(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    def missing(*args: Any, **kwargs: Any) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", missing)

    code, out, _ = _run(capsys, ["doctor", "--data-dir", str(data_dir)])

    assert code == 0
    assert "skipped git hygiene" in out


def test_doctor_treats_a_missing_api_key_as_a_note(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    _fake_git(monkeypatch, returncode=1)

    code, out, _ = _run(capsys, ["doctor", "--data-dir", str(data_dir)])

    assert code == 0
    assert "note llm api key" in out
    assert "DA_LLM_API_KEY is not set" in out


def test_demo_writes_one_run_and_leaks_no_secret(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    dummy_key: str,
) -> None:
    monkeypatch.setenv("DA_LLM_API_KEY", dummy_key)

    code, out, err = _run(capsys, ["demo", "--data-dir", str(data_dir)])

    assert code == 0, err
    run_dir = next((data_dir / "observability" / "runs").iterdir())
    assert (run_dir / "run.json").is_file()
    assert (run_dir / "summary.json").is_file()
    events = [
        json.loads(line)
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["status"] for event in events].count("error") == 1
    assert str(run_dir) in out
    for path in data_dir.rglob("*"):
        if path.is_file():
            assert dummy_key not in path.read_text(encoding="utf-8", errors="replace")


def test_demo_with_observability_disabled_writes_no_run(
    capsys: pytest.CaptureFixture[str], data_dir: Path
) -> None:
    code, out, err = _run(
        capsys, ["demo", "--data-dir", str(data_dir), "--set", "observability_enabled=false"]
    )

    assert code == 0, err
    assert "observability is disabled" in out
    assert not (data_dir / "observability").exists()


class _FakeWatcher:
    """Stand-in for ``SettingsWatcher`` that publishes one reload and records its lifecycle."""

    instances: ClassVar[list[_FakeWatcher]] = []

    def __init__(
        self,
        manager: Any,
        interval_s: float | None = None,
        on_change: Callable[[ReloadResult], None] | None = None,
    ) -> None:
        self.manager = manager
        self.interval_s = interval_s
        self.on_change = on_change
        self.started = False
        self.stopped = False
        _FakeWatcher.instances.append(self)

    def start(self) -> None:
        """Publish one applied change as if the config file had been edited."""
        self.started = True
        if self.on_change is not None:
            self.on_change(
                ReloadResult(
                    changed={"log_level": ("INFO", "DEBUG")},
                    requires_restart=(),
                    problems=(),
                )
            )

    def stop(self) -> None:
        """Record that the CLI stopped the watcher."""
        self.stopped = True


class _InterruptingTime:
    """Stand-in for the ``time`` module whose sleep raises ``KeyboardInterrupt`` (Ctrl-C)."""

    def sleep(self, seconds: float) -> None:
        raise KeyboardInterrupt


def test_config_watch_reports_an_applied_change(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
) -> None:
    _FakeWatcher.instances = []
    monkeypatch.setattr("desktop_assistant.cli.SettingsWatcher", _FakeWatcher)
    monkeypatch.setattr("desktop_assistant.cli.time", _InterruptingTime())

    code, out, err = _run(capsys, ["config", "watch", "--data-dir", str(data_dir)])

    assert code == 0, err
    assert "applied: log_level INFO -> DEBUG" in out
    watcher = _FakeWatcher.instances[-1]
    assert watcher.started is True
    assert watcher.stopped is True


def test_version_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = _run(capsys, ["--version"])

    assert code == 0
    assert __version__ in out
