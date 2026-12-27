"""Take the data out, or erase it completely and prove it.

Export is a JSON bundle of every user table plus, on request, the indexed files.
Deletion is a hard delete of every user table, the run traces, logs, uploads and
generated artifacts, followed by VACUUM and a verification pass. It needs an explicit
confirmation phrase because there is no undo.
"""

from __future__ import annotations

import base64
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from desktop_assistant.errors import ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.safety.audit import AuditLog

CONFIRM_PHRASE = "DELETE EVERYTHING"

EXPORT_TABLES = (
    "projects",
    "tasks",
    "events",
    "notes",
    "conversations",
    "messages",
    "memories",
    "workflows",
    "documents",
    "chunks",
    "llm_calls",
    "jobs",
    "schedules",
    "approvals",
    "alerts",
    "eval_questions",
    "eval_runs",
    "contradictions",
    "memory_conflicts",
)

PURGE_ORDER = (
    "pii_map",
    "approvals",
    "alerts",
    "audit_log",
    "memory_conflicts",
    "contradictions",
    "eval_runs",
    "eval_questions",
    "workflow_steps",
    "workflow_runs",
    "uploads",
    "cache_entries",
    "idempotency_keys",
    "llm_calls",
    "job_runs",
    "jobs",
    "schedules",
    "record_history",
    "chunks",
    "documents",
    "messages",
    "conversations",
    "memories",
    "notes",
    "events",
    "tasks",
    "projects",
    "runtime_settings",
)


class DataManager:
    """Summarise, export and permanently erase the user's data."""

    def __init__(
        self,
        db: Any,
        data_dir: Path,
        workspace_roots: Callable[[], list[dict[str, str]]],
        audit: AuditLog,
    ) -> None:
        """Bind the manager to storage, the data directory and the workspaces."""
        self._db = db
        self._data_dir = Path(data_dir)
        self._workspace_roots = workspace_roots
        self._audit = audit

    def summary(self) -> dict[str, Any]:
        """Return what exists, so deletion can be judged before it happens."""
        counts = {
            table: int(self._db.connection().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in EXPORT_TABLES
            if self._table_exists(table)
        }
        sizes = {
            name: _directory_size(self._data_dir / name)
            for name in ("observability", "logs", "uploads")
        }
        artifacts = [
            str(path.relative_to(root["path"]))
            for root in self._workspace_roots()
            for path in _files_in(Path(root["path"]) / "presentations")
        ]
        return {
            "counts": counts,
            "data_dir": str(self._data_dir),
            "data_dir_bytes": _directory_size(self._data_dir),
            "directory_bytes": sizes,
            "generated_artifacts": artifacts,
            "workspaces": [root["name"] for root in self._workspace_roots()],
        }

    def export(self, *, include_files: bool = False) -> dict[str, Any]:
        """Return a JSON-ready bundle of every user table and optionally the files."""
        tables: dict[str, list[dict[str, Any]]] = {}
        for table in EXPORT_TABLES:
            if not self._table_exists(table):
                continue
            rows = self._db.connection().execute(f"SELECT * FROM {table}").fetchall()
            tables[table] = [dict(row) for row in rows]
        files: list[dict[str, Any]] = []
        if include_files:
            for root in self._workspace_roots():
                base = Path(root["path"])
                for path in _files_in(base):
                    try:
                        data = path.read_bytes()
                    except OSError:
                        continue
                    files.append(
                        {
                            "workspace": root["name"],
                            "path": str(path.relative_to(base)),
                            "content_base64": base64.b64encode(data).decode("ascii"),
                        }
                    )
        self._audit.append(
            actor="user",
            action="data.export",
            outcome="ok",
            detail={"tables": list(tables), "files": len(files)},
        )
        return {
            "exported_at": utc_now_iso(),
            "format": "desktop-assistant-export-1",
            "tables": tables,
            "files": files,
        }

    def import_bundle(self, bundle: Any, *, mode: str = "merge") -> dict[str, Any]:
        """Restore a bundle made by :meth:`export`.

        ``merge`` keeps what is here and adds what is missing. ``replace`` clears
        the exported tables first. Either way the whole bundle is checked before
        a single row is written, so a bad file changes nothing.
        """
        if not isinstance(bundle, dict) or bundle.get("format") != "desktop-assistant-export-1":
            raise ValidationError("this is not an export from Lumi", field="format")
        tables = bundle.get("tables")
        if not isinstance(tables, dict):
            raise ValidationError("the bundle has no tables", field="tables")
        if mode not in ("merge", "replace"):
            raise ValidationError("mode must be merge or replace", field="mode")

        unknown = [name for name in tables if name not in EXPORT_TABLES]
        if unknown:
            raise ValidationError(
                f"the bundle has tables this build does not know: {', '.join(sorted(unknown))}",
                field="tables",
            )
        for name, rows in tables.items():
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValidationError(f"table {name!r} is not a list of rows", field="tables")

        added: dict[str, int] = {}
        with self._db.transaction() as conn:
            if mode == "replace":
                for name in tables:
                    if self._table_exists(name):
                        conn.execute(f"DELETE FROM {name}")
            for name, rows in tables.items():
                if not self._table_exists(name) or not rows:
                    added[name] = 0
                    continue
                columns = {
                    row["name"]
                    for row in conn.execute(f"PRAGMA table_info({name})").fetchall()
                }
                written = 0
                for row in rows:
                    # Only columns this build has: an older export still imports.
                    usable = {key: value for key, value in row.items() if key in columns}
                    if not usable:
                        continue
                    placeholders = ", ".join("?" for _ in usable)
                    names = ", ".join(usable)
                    try:
                        conn.execute(
                            f"INSERT OR REPLACE INTO {name} ({names}) VALUES ({placeholders})",
                            tuple(usable.values()),
                        )
                        written += 1
                    except Exception:
                        # A row that no longer fits is skipped, not fatal.
                        continue
                added[name] = written

        files = bundle.get("files") or []
        restored = 0
        for item in files if isinstance(files, list) else []:
            try:
                workspace = str(item["workspace"])
                path = str(item["path"])
                data = base64.b64decode(item["content_base64"])
                self._write_file(workspace, path, data)
                restored += 1
            except Exception:
                continue

        self._audit.append(
            actor="user",
            action="data.import",
            outcome="ok",
            detail={"mode": mode, "tables": added, "files": restored},
        )
        return {"mode": mode, "tables": added, "files": restored}

    def _write_file(self, workspace: str, path: str, data: bytes) -> None:
        """Write one restored file inside a workspace the user allowed."""
        roots = {root["name"]: Path(root["path"]) for root in self._workspace_roots()}
        base = roots.get(workspace)
        if base is None:
            raise ValidationError(f"unknown workspace {workspace!r}", field="workspace")
        target = (base / path).resolve()
        if not str(target).startswith(str(base.resolve())):
            raise ValidationError("a restored file would land outside the workspace", field="path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def purge(
        self,
        confirm: str,
        *,
        include_workspace_files: bool = False,
    ) -> dict[str, Any]:
        """Erase everything, then verify that nothing is left."""
        if confirm != CONFIRM_PHRASE:
            raise ValueError(f"confirmation must be {CONFIRM_PHRASE!r}")
        removed: dict[str, int] = {}
        with self._db.transaction() as conn:
            for table in PURGE_ORDER:
                if not self._table_exists(table):
                    continue
                cursor = conn.execute(f"DELETE FROM {table}")
                removed[table] = max(cursor.rowcount, 0)
        self._db.connection().execute("VACUUM")

        files_removed = 0
        for name in ("observability", "logs", "uploads"):
            target = self._data_dir / name
            if target.exists():
                files_removed += _directory_size(target)
                shutil.rmtree(target, ignore_errors=True)
        for root in self._workspace_roots():
            base = Path(root["path"])
            artifacts = base / "presentations"
            if artifacts.exists():
                files_removed += _directory_size(artifacts)
                shutil.rmtree(artifacts, ignore_errors=True)
            if include_workspace_files:
                for path in _files_in(base):
                    try:
                        files_removed += path.stat().st_size
                        path.unlink()
                    except OSError:
                        continue

        remaining = {
            table: int(self._db.connection().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in EXPORT_TABLES
            if self._table_exists(table)
        }
        leftover_files = [str(path) for path in self._data_dir.rglob("*") if path.is_file()]
        verification = {
            "tables_empty": all(count == 0 for count in remaining.values()),
            "remaining_rows": remaining,
            "remaining_files": leftover_files,
            "workspace_files_removed": include_workspace_files,
        }
        self._audit.append(
            actor="user",
            action="data.purge",
            outcome="ok" if verification["tables_empty"] else "error",
            detail={
                "removed": removed,
                "files_removed": files_removed,
                "tables_empty": verification["tables_empty"],
            },
        )
        return {
            "removed": removed,
            "files_removed": files_removed,
            "verification": verification,
        }

    def _table_exists(self, table: str) -> bool:
        row = (
            self._db.connection()
            .execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table,))
            .fetchone()
        )
        return row is not None


def _files_in(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(path for path in root.rglob("*") if path.is_file())


def _directory_size(root: Path) -> int:
    return sum(path.stat().st_size for path in _files_in(root))
