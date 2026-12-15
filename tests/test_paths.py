"""Tests for platform data-directory resolution, creation and layout."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from desktop_assistant import paths
from desktop_assistant.errors import ConfigError


def _pretend_platform(
    monkeypatch: pytest.MonkeyPatch,
    *,
    sys_platform: str,
    os_name: str,
    environ: dict[str, str] | None = None,
) -> None:
    """Impersonate another platform without mutating the real ``os`` and ``sys`` modules."""
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform=sys_platform))
    monkeypatch.setattr(paths, "os", SimpleNamespace(name=os_name, environ=dict(environ or {})))


def test_default_data_dir_on_linux_uses_xdg_data_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pretend_platform(
        monkeypatch,
        sys_platform="linux",
        os_name="posix",
        environ={"XDG_DATA_HOME": str(tmp_path / "xdg")},
    )

    assert paths.default_data_dir() == tmp_path / "xdg" / "desktop-assistant"


def test_default_data_dir_on_linux_falls_back_to_local_share(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pretend_platform(monkeypatch, sys_platform="linux", os_name="posix")

    expected = tmp_path / "home" / ".local" / "share" / "desktop-assistant"
    assert paths.default_data_dir() == expected


def test_default_data_dir_on_macos_uses_application_support(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pretend_platform(monkeypatch, sys_platform="darwin", os_name="posix")

    expected = tmp_path / "home" / "Library" / "Application Support" / "desktop-assistant"
    assert paths.default_data_dir() == expected


def test_default_data_dir_on_windows_uses_local_app_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pretend_platform(
        monkeypatch,
        sys_platform="win32",
        os_name="nt",
        environ={"LOCALAPPDATA": str(tmp_path / "appdata")},
    )

    assert paths.default_data_dir() == tmp_path / "appdata" / "desktop-assistant"


def test_default_data_dir_on_windows_falls_back_to_appdata_local(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _pretend_platform(monkeypatch, sys_platform="win32", os_name="nt")

    expected = tmp_path / "home" / "AppData" / "Local" / "desktop-assistant"
    assert paths.default_data_dir() == expected


def test_resolve_data_dir_expands_home_and_variables(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DA_TEST_ROOT", str(tmp_path / "root"))

    assert paths.resolve_data_dir("~/one") == tmp_path / "home" / "one"
    assert paths.resolve_data_dir("$DA_TEST_ROOT/two") == tmp_path / "root" / "two"


def test_resolve_data_dir_returns_an_absolute_path() -> None:
    assert paths.resolve_data_dir("relative/data").is_absolute()


def test_resolve_data_dir_creates_nothing(tmp_path: Path) -> None:
    target = tmp_path / "not" / "created"

    resolved = paths.resolve_data_dir(target)

    assert resolved == target
    assert not resolved.exists()


def test_ensure_data_dir_creates_a_nested_private_directory(data_dir: Path) -> None:
    nested = data_dir / "a" / "b"

    created = paths.ensure_data_dir(nested)

    assert created == nested
    assert nested.is_dir()
    assert stat.S_IMODE(nested.stat().st_mode) == 0o700


def test_ensure_data_dir_rejects_a_file_path(tmp_path: Path) -> None:
    blocker = tmp_path / "data"
    blocker.write_text("not a directory", encoding="utf-8")

    with pytest.raises(ConfigError) as excinfo:
        paths.ensure_data_dir(blocker)

    assert "is not a directory" in str(excinfo.value)


def test_ensure_data_dir_reports_an_unwritable_directory(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        paths,
        "os",
        SimpleNamespace(access=lambda *args, **kwargs: False, W_OK=os.W_OK),
    )

    with pytest.raises(ConfigError) as excinfo:
        paths.ensure_data_dir(data_dir)

    assert "is not writable" in str(excinfo.value)


def test_observability_layout_nests_runs_under_the_observability_root(data_dir: Path) -> None:
    root = paths.observability_root(data_dir)

    assert root == data_dir / "observability"
    assert paths.runs_dir(data_dir) == root / "runs"
    assert paths.logs_dir(data_dir) == data_dir / "logs"
