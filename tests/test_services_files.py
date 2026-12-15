"""The workspace boundary: every file operation stays inside a named folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from desktop_assistant.errors import (
    AccessError,
    NotFoundError,
    ValidationError,
    WorkspaceNotFoundError,
)
from desktop_assistant.services import Services
from desktop_assistant.services.files import MAX_WRITE_BYTES


def test_round_trip_write_read_list_delete(services: Services) -> None:
    written = services.files.write("work", "notes/day.txt", b"hello")
    assert written["path"] == "notes/day.txt"
    assert services.files.read("work", "notes/day.txt") == b"hello"
    entries = services.files.list("work", "notes")
    assert [entry["name"] for entry in entries] == ["day.txt"]
    assert entries[0]["type"] == "file"
    services.files.delete("work", "notes/day.txt")
    with pytest.raises(NotFoundError):
        services.files.read("work", "notes/day.txt")


def test_roots_are_listed(services: Services, api_settings) -> None:
    roots = services.files.roots()
    assert roots == [{"name": "work", "path": str(api_settings.data_dir / "work")}]


def test_unknown_workspace_is_not_found(services: Services) -> None:
    with pytest.raises(WorkspaceNotFoundError):
        services.files.read("personal", "x.txt")


@pytest.mark.parametrize(
    "path",
    ["/etc/passwd", "../outside.txt", "notes/../../outside.txt", "notes/../.."],
)
def test_paths_outside_the_workspace_are_refused(services: Services, path: str) -> None:
    with pytest.raises(AccessError):
        services.files.resolve("work", path)


def test_symlink_escaping_the_workspace_is_refused(services: Services, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = services.files.resolve("work", "link.txt")
    link.symlink_to(outside)
    with pytest.raises(AccessError):
        services.files.read("work", "link.txt")


def test_null_byte_is_refused(services: Services) -> None:
    with pytest.raises(AccessError):
        services.files.resolve("work", "bad\x00name")


def test_write_limit(services: Services) -> None:
    with pytest.raises(ValidationError):
        services.files.write("work", "big.bin", b"x" * (MAX_WRITE_BYTES + 1))


def test_delete_refuses_directories(services: Services) -> None:
    services.files.write("work", "dir/file.txt", b"x")
    with pytest.raises(ValidationError):
        services.files.delete("work", "dir")


def test_list_missing_directory_is_not_found(services: Services) -> None:
    with pytest.raises(NotFoundError):
        services.files.list("work", "missing")


def test_listing_a_file_is_rejected(services: Services) -> None:
    services.files.write("work", "file.txt", b"x")
    with pytest.raises(ValidationError):
        services.files.list("work", "file.txt")


def test_write_is_atomic_and_private(services: Services) -> None:
    services.files.write("work", "secret.txt", b"x")
    target = services.files.resolve("work", "secret.txt")
    assert (target.stat().st_mode & 0o777) == 0o600
    assert not list(target.parent.glob(".*.tmp"))
