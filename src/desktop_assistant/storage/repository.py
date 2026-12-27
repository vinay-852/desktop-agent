"""The data-access layer: repositories that hide SQL behind record objects.

All writes go through one generic implementation, which is what keeps the rules
consistent across tables: optimistic version checks, a history row in the same
transaction, soft deletion, and cascades declared in the table spec rather than
repeated in every repository.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, ClassVar
from uuid import uuid4

from desktop_assistant.errors import (
    ConflictError,
    MergeConflictError,
    NotFoundError,
    StorageError,
)
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database
from desktop_assistant.storage.history import history_for, record_change, snapshot
from desktop_assistant.storage.merge import three_way_merge
from desktop_assistant.storage.models import (
    ChangeRecord,
    Conversation,
    Event,
    Memory,
    Message,
    Note,
    Project,
    Task,
    Workflow,
)

_BASE_COLUMNS = ("id", "created_at", "updated_at", "deleted_at", "version")


@dataclass(frozen=True)
class ChildSpec:
    """A table whose rows are hidden and restored together with their parent."""

    table: str
    column: str
    entity_type: str
    json_fields: frozenset[str] = frozenset()


@dataclass(frozen=True)
class TableSpec:
    """Everything the generic repository needs to know about one table."""

    name: str
    entity_type: str
    prefix: str
    model: type[Any]
    fields: tuple[str, ...]
    required: frozenset[str] = frozenset()
    defaults: dict[str, Any] = dataclass_field(default_factory=dict)
    json_fields: frozenset[str] = frozenset()
    bool_fields: frozenset[str] = frozenset()
    children: tuple[ChildSpec, ...] = ()
    searchable: bool = False

    @property
    def columns(self) -> tuple[str, ...]:
        """Every column of the table, in insert order."""
        return (*_BASE_COLUMNS, *self.fields)


class Repository:
    """Create, read, update, soft-delete and restore records of one kind."""

    spec: ClassVar[TableSpec]

    def __init__(self, db: Database) -> None:
        """Bind the repository to a database; no connection is opened yet."""
        self._db = db

    @property
    def entity_type(self) -> str:
        """The name used for this kind of record in history rows."""
        return self.spec.entity_type

    def new_id(self) -> str:
        """Return a fresh identifier for this kind of record."""
        return f"{self.spec.prefix}_{uuid4().hex[:16]}"

    def create(
        self,
        *,
        entity_id: str | None = None,
        actor: str | None = None,
        run_id: str | None = None,
        **fields: Any,
    ) -> Any:
        """Insert a record, record its creation in history and return it."""
        self._check_fields(fields)
        missing = self.spec.required - fields.keys()
        if missing:
            raise ValueError(f"{self.entity_type} needs {', '.join(sorted(missing))}")
        now = utc_now_iso()
        row: dict[str, Any] = {
            "id": entity_id or self.new_id(),
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
            "version": 1,
            **self.spec.defaults,
            **fields,
        }
        columns = ", ".join(row)
        placeholders = ", ".join("?" for _ in row)
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    f"INSERT INTO {self.spec.name} ({columns}) VALUES ({placeholders})",
                    [self._encode(name, value) for name, value in row.items()],
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(self._explain(exc)) from exc
            # Read the row back so database defaults and NULLs are part of the record.
            stored = dict(
                conn.execute(
                    f"SELECT * FROM {self.spec.name} WHERE id = ?", (row["id"],)
                ).fetchone()
            )
            record_change(
                conn,
                entity_type=self.entity_type,
                entity_id=row["id"],
                version=1,
                kind="create",
                before=None,
                after=self._as_snapshot(stored),
                actor=actor,
                run_id=run_id,
            )
        return self._model(stored)

    def get(self, entity_id: str, *, include_deleted: bool = False) -> Any | None:
        """Return one record, or ``None`` when it is absent (or softly deleted)."""
        row = (
            self._db.connection()
            .execute(f"SELECT * FROM {self.spec.name} WHERE id = ?", (entity_id,))
            .fetchone()
        )
        if row is None or (row["deleted_at"] is not None and not include_deleted):
            return None
        return self._model(row)

    def require(self, entity_id: str, *, include_deleted: bool = False) -> Any:
        """Return one record or raise :class:`NotFoundError`."""
        record = self.get(entity_id, include_deleted=include_deleted)
        if record is None:
            raise NotFoundError(self.entity_type, entity_id)
        return record

    def list(
        self,
        *,
        include_deleted: bool = False,
        limit: int | None = None,
        offset: int = 0,
        order_by: str = "updated_at",
        descending: bool = True,
        **filters: Any,
    ) -> list[Any]:
        """Return records matching simple equality filters."""
        if order_by not in self.spec.columns:
            raise ValueError(f"cannot order {self.entity_type} by {order_by!r}")
        where, params = self._where(include_deleted, filters)
        direction = "DESC" if descending else "ASC"
        sql = f"SELECT * FROM {self.spec.name} {where} ORDER BY {order_by} {direction}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        rows = self._db.connection().execute(sql, params).fetchall()
        return [self._model(row) for row in rows]

    def count(self, *, include_deleted: bool = False, **filters: Any) -> int:
        """Count records matching the same filters as :meth:`list`."""
        where, params = self._where(include_deleted, filters)
        row = (
            self._db.connection()
            .execute(f"SELECT COUNT(*) FROM {self.spec.name} {where}", params)
            .fetchone()
        )
        return int(row[0])

    def _where(self, include_deleted: bool, filters: dict[str, Any]) -> tuple[str, list[Any]]:
        self._check_fields(filters, allow_base=True)
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
        for name, value in filters.items():
            if value is None:
                clauses.append(f"{name} IS NULL")
            else:
                clauses.append(f"{name} = ?")
                params.append(self._encode(name, value))
        return (f"WHERE {' AND '.join(clauses)}" if clauses else ""), params

    def update(
        self,
        entity_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        run_id: str | None = None,
        **changes: Any,
    ) -> Any:
        """Apply ``changes`` when the stored version matches ``expected_version``."""
        self._check_fields(changes)
        if not changes:
            return self.require(entity_id)
        with self._db.transaction() as conn:
            current = self._row(conn, entity_id)
            self._check_version(current, entity_id, expected_version)
            return self._apply(conn, current, changes, "update", actor, run_id)

    def delete(
        self,
        entity_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        run_id: str | None = None,
    ) -> Any:
        """Soft-delete a record, plus any children declared in its table spec."""
        with self._db.transaction() as conn:
            current = self._row(conn, entity_id)
            self._check_version(current, entity_id, expected_version)
            now = utc_now_iso()
            new_version = current["version"] + 1
            conn.execute(
                f"UPDATE {self.spec.name} SET deleted_at = ?, version = ?, updated_at = ? "
                "WHERE id = ? AND version = ?",
                (now, new_version, now, entity_id, current["version"]),
            )
            for child in self.spec.children:
                rows = conn.execute(
                    f"SELECT * FROM {child.table} WHERE {child.column} = ? AND deleted_at IS NULL",
                    (entity_id,),
                ).fetchall()
                for row in rows:
                    conn.execute(
                        f"UPDATE {child.table} SET deleted_at = ?, deleted_with = ?, "
                        "updated_at = ?, version = version + 1 WHERE id = ?",
                        (now, entity_id, now, row["id"]),
                    )
                    record_change(
                        conn,
                        entity_type=child.entity_type,
                        entity_id=row["id"],
                        version=int(row["version"]) + 1,
                        kind="delete",
                        before=self._snapshot_of(child, dict(row)),
                        after=None,
                        actor=actor,
                        run_id=run_id,
                    )
            after = dict(current, deleted_at=now, version=new_version, updated_at=now)
            record_change(
                conn,
                entity_type=self.entity_type,
                entity_id=entity_id,
                version=new_version,
                kind="delete",
                before=self._as_snapshot(current),
                after=None,
                actor=actor,
                run_id=run_id,
            )
        return self._model(after)

    def restore(
        self,
        entity_id: str,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        run_id: str | None = None,
    ) -> Any:
        """Bring back a softly deleted record and the children deleted with it."""
        with self._db.transaction() as conn:
            current = self._row(conn, entity_id, include_deleted=True)
            self._check_version(current, entity_id, expected_version)
            if current["deleted_at"] is None:
                return self.spec.model(**current)
            now = utc_now_iso()
            new_version = current["version"] + 1
            conn.execute(
                f"UPDATE {self.spec.name} SET deleted_at = NULL, version = ?, updated_at = ? "
                "WHERE id = ? AND version = ?",
                (new_version, now, entity_id, current["version"]),
            )
            for child in self.spec.children:
                rows = conn.execute(
                    f"SELECT * FROM {child.table} WHERE deleted_with = ?", (entity_id,)
                ).fetchall()
                for row in rows:
                    conn.execute(
                        f"UPDATE {child.table} SET deleted_at = NULL, deleted_with = NULL, "
                        "updated_at = ?, version = version + 1 WHERE id = ?",
                        (now, row["id"]),
                    )
                    record_change(
                        conn,
                        entity_type=child.entity_type,
                        entity_id=row["id"],
                        version=int(row["version"]) + 1,
                        kind="restore",
                        before=self._snapshot_of(child, dict(row)),
                        after=self._snapshot_of(
                            child, dict(row, deleted_at=None, deleted_with=None)
                        ),
                        actor=actor,
                        run_id=run_id,
                    )
            after = dict(current, deleted_at=None, version=new_version, updated_at=now)
            record_change(
                conn,
                entity_type=self.entity_type,
                entity_id=entity_id,
                version=new_version,
                kind="restore",
                before=self._as_snapshot(current),
                after=self._as_snapshot(after),
                actor=actor,
                run_id=run_id,
            )
        return self._model(after)

    def history(self, entity_id: str) -> list[ChangeRecord]:
        """Return the append-only history of one record."""
        return history_for(self._db.connection(), self.entity_type, entity_id)

    def snapshot(self, entity_id: str, version: int) -> dict[str, Any] | None:
        """Return the stored state of a record at ``version``, if it is in history."""
        return snapshot(self._db.connection(), self.entity_type, entity_id, version)

    def restore_version(
        self,
        entity_id: str,
        version: int,
        *,
        expected_version: int | None = None,
        actor: str | None = None,
        run_id: str | None = None,
    ) -> Any:
        """Reapply an earlier state as a new version, keeping history intact."""
        target = self.snapshot(entity_id, version)
        with self._db.transaction() as conn:
            current = self._row(conn, entity_id, include_deleted=True)
            if target is None:
                if current["deleted_at"] is None:
                    raise NotFoundError(f"{self.entity_type} version", f"{entity_id}@{version}")
                # No such version, but the record is deleted: bring the record back.
                return self._apply(conn, current, {"deleted_at": None}, "restore", actor, run_id)
            self._check_version(current, entity_id, expected_version)
            changes = {name: target[name] for name in self.spec.fields if name in target}
            if current["deleted_at"] is not None:
                changes["deleted_at"] = None
            return self._apply(conn, current, changes, "restore", actor, run_id)

    def _apply(
        self,
        conn: sqlite3.Connection,
        current: dict[str, Any],
        changes: dict[str, Any],
        kind: str,
        actor: str | None,
        run_id: str | None,
    ) -> Any:
        """Write one versioned update and its history row; the caller holds the lock."""
        now = utc_now_iso()
        new_version = current["version"] + 1
        assignments = ", ".join(f"{name} = ?" for name in changes)
        params = [self._encode(name, value) for name, value in changes.items()]
        try:
            cursor = conn.execute(
                f"UPDATE {self.spec.name} SET {assignments}, updated_at = ?, version = ? "
                "WHERE id = ? AND version = ?",
                (*params, now, new_version, current["id"], current["version"]),
            )
        except sqlite3.IntegrityError as exc:
            raise StorageError(self._explain(exc)) from exc
        if cursor.rowcount == 0:
            stored = conn.execute(
                f"SELECT version FROM {self.spec.name} WHERE id = ?", (current["id"],)
            ).fetchone()
            raise ConflictError(
                self.entity_type,
                current["id"],
                current["version"],
                int(stored["version"]) if stored else 0,
            )
        encoded = {name: self._encode(name, value) for name, value in changes.items()}
        after = dict(current, **encoded, updated_at=now, version=new_version)
        record_change(
            conn,
            entity_type=self.entity_type,
            entity_id=current["id"],
            version=new_version,
            kind=kind,
            before=self._as_snapshot(current),
            after=self._as_snapshot(after),
            actor=actor,
            run_id=run_id,
        )
        return self._model(after)

    def _row(
        self, conn: sqlite3.Connection, entity_id: str, *, include_deleted: bool = False
    ) -> dict[str, Any]:
        row = conn.execute(f"SELECT * FROM {self.spec.name} WHERE id = ?", (entity_id,)).fetchone()
        if row is None or (row["deleted_at"] is not None and not include_deleted):
            raise NotFoundError(self.entity_type, entity_id)
        return dict(row)

    def _check_version(
        self, current: dict[str, Any], entity_id: str, expected_version: int | None
    ) -> None:
        if expected_version is not None and current["version"] != expected_version:
            raise ConflictError(self.entity_type, entity_id, expected_version, current["version"])

    def _check_fields(self, fields: Any, *, allow_base: bool = False) -> None:
        allowed = set(self.spec.fields)
        if allow_base:
            allowed |= set(_BASE_COLUMNS)
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"{self.entity_type} has no field {', '.join(sorted(unknown))}")

    def _model(self, row: sqlite3.Row | dict[str, Any]) -> Any:
        values = dict(row)
        for name in self.spec.json_fields:
            values[name] = self._decode(values.get(name))
        for name in self.spec.bool_fields:
            values[name] = bool(values.get(name))
        return self.spec.model(**values)

    def _encode(self, name: str, value: Any) -> Any:
        if name in self.spec.json_fields:
            return json.dumps(value, sort_keys=True)
        if isinstance(value, bool):
            return int(value)
        return value

    def _decode(self, value: Any) -> Any:
        if isinstance(value, (str, bytes)):
            return json.loads(value)
        return value

    def _as_snapshot(self, row: dict[str, Any]) -> dict[str, Any]:
        snapshot_row = dict(row)
        for name in self.spec.json_fields:
            snapshot_row[name] = self._decode(snapshot_row.get(name))
        for name in self.spec.bool_fields:
            snapshot_row[name] = bool(snapshot_row.get(name))
        return snapshot_row

    def _snapshot_of(self, child: ChildSpec, row: dict[str, Any]) -> dict[str, Any]:
        """Decode a child row's JSON columns for its history entry."""
        snapshot_row = dict(row)
        for name in child.json_fields:
            snapshot_row[name] = self._decode(snapshot_row.get(name))
        return snapshot_row

    def _explain(self, exc: sqlite3.IntegrityError) -> str:
        message = str(exc)
        if "FOREIGN KEY" in message:
            return f"{self.entity_type} refers to a record that does not exist ({message})"
        return f"{self.entity_type} was rejected by the database ({message})"


class ProjectRepository(Repository):
    """Projects group other records; deleting one never deletes them."""

    spec = TableSpec(
        name="projects",
        entity_type="project",
        prefix="prj",
        model=Project,
        fields=("name", "description"),
        required=frozenset({"name"}),
    )


class TaskRepository(Repository):
    """Tasks carry status, priority and an optional due date."""

    spec = TableSpec(
        name="tasks",
        entity_type="task",
        prefix="tsk",
        model=Task,
        fields=("project_id", "title", "details", "status", "priority", "due_at", "completed_at"),
        required=frozenset({"title"}),
        defaults={"details": "", "status": "open", "priority": 3},
        searchable=True,
    )


class EventRepository(Repository):
    """Calendar events; the start time is required and stored as ISO-8601."""

    spec = TableSpec(
        name="events",
        entity_type="event",
        prefix="evt",
        model=Event,
        fields=(
            "project_id",
            "title",
            "starts_at",
            "ends_at",
            "location",
            "details",
            "series_id",
            "recurrence_rule",
            "original_start",
            "cancelled",
        ),
        required=frozenset({"title", "starts_at"}),
        defaults={"location": "", "details": "", "cancelled": False},
        json_fields=frozenset({"recurrence_rule"}),
        bool_fields=frozenset({"cancelled"}),
    )


class NoteRepository(Repository):
    """Notes; ``update_merged`` combines two writers when their edits do not overlap."""

    spec = TableSpec(
        name="notes",
        entity_type="note",
        prefix="note",
        model=Note,
        fields=("project_id", "title", "body", "pinned"),
        required=frozenset(),
        defaults={"title": "", "body": "", "pinned": 0},
        bool_fields=frozenset({"pinned"}),
        searchable=True,
    )

    def update_merged(
        self,
        entity_id: str,
        *,
        base_version: int,
        body: str,
        expected_version: int | None = None,
        actor: str | None = None,
        run_id: str | None = None,
    ) -> Note:
        """Merge a writer's ``body`` into the current note, refusing overlapping edits.

        ``base_version`` is the version the writer started from, so edits to different
        lines are combined and edits to the same lines raise :class:`MergeConflictError`
        carrying the marked text.
        """
        current = self.require(entity_id)
        base = self.snapshot(entity_id, base_version)
        result = three_way_merge((base or {}).get("body", ""), current.body, body)
        if not result.clean:
            raise MergeConflictError("note", entity_id, result.text, result.conflicts)
        return self.update(
            entity_id,
            expected_version=expected_version or current.version,
            actor=actor,
            run_id=run_id,
            body=result.text,
        )


class ConversationRepository(Repository):
    """Conversations own their messages: deleting one hides them too."""

    spec = TableSpec(
        name="conversations",
        entity_type="conversation",
        prefix="conv",
        model=Conversation,
        fields=("title",),
        defaults={"title": ""},
        children=(ChildSpec("messages", "conversation_id", "message"),),
    )


class MessageRepository(Repository):
    """Messages belong to a conversation and are removed with it."""

    spec = TableSpec(
        name="messages",
        entity_type="message",
        prefix="msg",
        model=Message,
        fields=("conversation_id", "role", "content"),
        required=frozenset({"conversation_id", "role", "content"}),
        searchable=True,
    )


class WorkflowRepository(Repository):
    """Workflow definitions are stored as JSON and versioned like any other record."""

    spec = TableSpec(
        name="workflows",
        entity_type="workflow",
        prefix="wf",
        model=Workflow,
        fields=("name", "description", "definition", "status"),
        required=frozenset({"name"}),
        defaults={"description": "", "definition": {}, "status": "draft"},
        json_fields=frozenset({"definition"}),
    )


class MemoryRepository(Repository):
    """Long-term facts, grouped by ``kind`` and ``subject``."""

    spec = TableSpec(
        name="memories",
        entity_type="memory",
        prefix="mem",
        model=Memory,
        fields=(
            "kind",
            "subject",
            "content",
            "source",
            "confidence",
            "source_type",
            "source_ref",
            "fingerprint",
            "status",
            "last_confirmed_at",
            "supersedes_id",
        ),
        required=frozenset({"kind", "content"}),
        defaults={"subject": "", "source": "", "confidence": 0.7, "status": "active"},
    )
