"""File access confined to the folders the user named.

Every path is resolved and then checked against the workspace root, so ``..``,
absolute paths and symlinks that point outside are all refused. Reads and writes are
size-limited, and writes are atomic: a temporary file is renamed into place.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from desktop_assistant.errors import (
    AccessError,
    NotFoundError,
    ValidationError,
    WorkspaceNotFoundError,
)

MAX_READ_BYTES = 2_000_000
MAX_WRITE_BYTES = 2_000_000


class FileService:
    """List, read, write and delete files inside named workspaces."""

    def __init__(self, workspaces: Mapping[str, str]) -> None:
        """Bind the service to the configured workspace roots."""
        self._workspaces = dict(workspaces)

    def roots(self) -> list[dict[str, str]]:
        """Return the configured workspaces, sorted by name."""
        return [
            {"name": name, "path": str(Path(path).expanduser())}
            for name, path in sorted(self._workspaces.items())
        ]

    def resolve(self, workspace: str, path: str = "") -> Path:
        """Resolve a relative path inside a workspace, refusing anything outside it."""
        root = self._root(workspace)
        raw = str(path or "").strip()
        if "\x00" in raw:
            raise AccessError("path contains a null byte")
        relative = Path(raw)
        if relative.is_absolute():
            raise AccessError("path must be relative to the workspace")
        if ".." in relative.parts:
            raise AccessError("path must not contain '..'")
        candidate = (root / relative).resolve()
        if candidate != root and root not in candidate.parents:
            raise AccessError(f"path {raw!r} is outside workspace {workspace!r}")
        return candidate

    def list(self, workspace: str, path: str = "") -> list[dict[str, Any]]:
        """List one directory inside a workspace."""
        target = self.resolve(workspace, path)
        if not target.exists():
            raise NotFoundError("path", str(path or "."))
        if not target.is_dir():
            raise ValidationError("not a directory", field="path")
        entries: list[dict[str, Any]] = []
        for entry in sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
            try:
                stat = entry.stat()
            except OSError:
                continue
            entries.append(
                {
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(stat.st_mtime, UTC)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z"),
                }
            )
        return entries

    def read(self, workspace: str, path: str, *, max_bytes: int | None = None) -> bytes:
        """Read one file, refusing oversized files."""
        target = self.resolve(workspace, path)
        if not target.exists():
            raise NotFoundError("file", path)
        if not target.is_file():
            raise ValidationError("not a file", field="path")
        size = target.stat().st_size
        if size > (MAX_READ_BYTES if max_bytes is None else max_bytes):
            raise ValidationError(f"file is larger than {MAX_READ_BYTES} bytes", field="path")
        return target.read_bytes()

    def write(self, workspace: str, path: str, data: bytes) -> dict[str, Any]:
        """Write one file atomically, creating its folders inside the workspace."""
        if len(data) > MAX_WRITE_BYTES:
            raise ValidationError(
                f"content is larger than {MAX_WRITE_BYTES} bytes", field="content"
            )
        target = self.resolve(workspace, path)
        if target == self._root(workspace):
            raise ValidationError("path must name a file", field="path")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-check after creating folders: a symlink could have appeared in between.
        if target.resolve().parent != target.parent.resolve():
            raise AccessError(f"path {path!r} left workspace {workspace!r}")
        temporary = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
        temporary.write_bytes(data)
        temporary.chmod(0o600)
        temporary.replace(target)
        stat = target.stat()
        return {
            "name": target.name,
            "path": str(target.relative_to(self._root(workspace))),
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
        }

    def adopt(self, workspace: str, path: str, source: Path) -> dict[str, Any]:
        """Move a finished upload into the workspace atomically.

        Uploads have their own size limit, so this path does not apply the small
        in-memory write limit; it still refuses anything outside the workspace.
        """
        target = self.resolve(workspace, path)
        if target == self._root(workspace):
            raise ValidationError("path must name a file", field="path")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
        shutil.copyfile(source, temporary)
        temporary.chmod(0o600)
        temporary.replace(target)
        source.unlink(missing_ok=True)
        stat = target.stat()
        return {
            "name": target.name,
            "path": str(target.relative_to(self._root(workspace))),
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
        }

    def delete(self, workspace: str, path: str) -> None:
        """Delete one file; directories are refused."""
        target = self.resolve(workspace, path)
        if not target.exists():
            raise NotFoundError("file", path)
        if target.is_dir():
            raise ValidationError("only files can be deleted", field="path")
        target.unlink()

    def _root(self, workspace: str) -> Path:
        try:
            root = Path(self._workspaces[workspace]).expanduser()
        except KeyError:
            raise WorkspaceNotFoundError(workspace) from None
        return root.resolve()
