"""SQLite connection management, transactions and the migration runner.

One connection per thread, in WAL mode so a reader never blocks the writer, with
foreign keys enforced and a busy timeout so two processes queue instead of failing
immediately. Writes use ``BEGIN IMMEDIATE``: the write lock is taken up front, which
is what makes optimistic version checks reliable under concurrency.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from desktop_assistant.errors import SchemaError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.migrations import LATEST_VERSION, MIGRATIONS, Migration

_LEDGER_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""

_BY_VERSION = {migration.version: migration for migration in MIGRATIONS}


@dataclass(frozen=True)
class MigrationStatus:
    """One row of the schema ledger, or a migration still waiting to run."""

    version: int
    name: str
    applied_at: str | None
    pending: bool


def _run(conn: sqlite3.Connection, statements: tuple[str, ...]) -> None:
    for statement in statements:
        conn.execute(statement)


class Database:
    """A SQLite database file with per-thread connections and transactional writes."""

    def __init__(self, path: Path | str) -> None:
        """Record the database location; no file is touched until a connection is used."""
        self.path = Path(path)
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    def connection(self) -> sqlite3.Connection:
        """Return this thread's connection, opening and configuring it on first use."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False only allows close() from another thread; each thread
        # still owns its own connection and never shares it.
        conn = sqlite3.connect(
            self.path, timeout=5.0, isolation_level=None, check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        self.path.chmod(0o600)
        self._local.conn = conn
        with self._lock:
            self._connections.append(conn)
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Open a write transaction, or a savepoint when one is already open."""
        conn = self.connection()
        if conn.in_transaction:
            name = f"sp_{uuid4().hex[:8]}"
            conn.execute(f"SAVEPOINT {name}")
            try:
                yield conn
            except BaseException:
                conn.execute(f"ROLLBACK TO {name}")
                conn.execute(f"RELEASE {name}")
                raise
            conn.execute(f"RELEASE {name}")
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")

    def close(self) -> None:
        """Close every connection this instance opened, whichever thread opened it."""
        with self._lock:
            connections, self._connections = self._connections, []
        for conn in connections:
            conn.close()
        self._local = threading.local()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def _ledger(self) -> dict[int, sqlite3.Row]:
        conn = self.connection()
        conn.execute(_LEDGER_SQL)
        return {row["version"]: row for row in conn.execute("SELECT * FROM schema_migrations")}

    def status(self) -> list[MigrationStatus]:
        """Return every known migration with whether it is applied."""
        applied = self._ledger()
        return [
            MigrationStatus(
                version=migration.version,
                name=migration.name,
                applied_at=applied[migration.version]["applied_at"]
                if migration.version in applied
                else None,
                pending=migration.version not in applied,
            )
            for migration in MIGRATIONS
        ]

    def pending(self) -> list[Migration]:
        """Return the migrations this database still needs, in order."""
        applied = self._ledger()
        return [migration for migration in MIGRATIONS if migration.version not in applied]

    def migrate(self, target: int | None = None) -> list[Migration]:
        """Apply pending migrations up to ``target`` and return the ones that ran."""
        goal = LATEST_VERSION if target is None else target
        if goal not in _BY_VERSION:
            raise SchemaError(f"unknown schema version {goal}")
        applied = self._ledger()
        for version, row in applied.items():
            migration = _BY_VERSION.get(version)
            if migration is None:
                raise SchemaError(
                    f"database is at schema version {version}, which this build does not know"
                )
            if migration.checksum != row["checksum"]:
                raise SchemaError(
                    f"migration {version} ({migration.name}) was edited after it was applied; "
                    "add a new migration instead"
                )
        ran: list[Migration] = []
        for migration in MIGRATIONS:
            if migration.version in applied or migration.version > goal:
                continue
            with self.transaction() as conn:
                _run(conn, migration.up)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, checksum, applied_at) "
                    "VALUES (?, ?, ?, ?)",
                    (migration.version, migration.name, migration.checksum, utc_now_iso()),
                )
            ran.append(migration)
        return ran

    def downgrade(self, target: int) -> list[Migration]:
        """Reverse migrations above ``target`` and return the ones that were undone."""
        if target < 0 or target > LATEST_VERSION:
            raise SchemaError(f"unknown schema version {target}")
        applied = self._ledger()
        undone: list[Migration] = []
        for migration in reversed(MIGRATIONS):
            if migration.version <= target or migration.version not in applied:
                continue
            if migration.down is None:
                raise SchemaError(
                    f"migration {migration.version} ({migration.name}) cannot be reversed"
                )
            with self.transaction() as conn:
                _run(conn, migration.down)
                conn.execute(
                    "DELETE FROM schema_migrations WHERE version = ?", (migration.version,)
                )
            undone.append(migration)
        return undone

    def integrity(self) -> str:
        """Run SQLite's integrity check and return its verdict."""
        return str(self.connection().execute("PRAGMA integrity_check").fetchone()[0])
