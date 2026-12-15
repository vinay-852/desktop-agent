"""Retention: what is kept, for how long, and what gets erased.

The rules are deliberately conservative: user content (notes, tasks, events,
conversations, workflows, memories) is never erased by age. Only three things expire -
records the user already deleted, their change history, and observability runs - and
every rule can be previewed before it deletes anything.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from desktop_assistant.paths import observability_root
from desktop_assistant.storage.database import Database

SOFT_DELETE_TABLES = (
    "messages",
    "conversations",
    "memories",
    "workflows",
    "notes",
    "events",
    "tasks",
    "projects",
)


@dataclass(frozen=True)
class RetentionAction:
    """One retention rule and how many items it currently covers."""

    category: str
    days: int
    count: int
    description: str


def _trash_description(days: int) -> str:
    """Explain in plain terms what the trash window erases."""
    return f"records deleted more than {days} days ago (already hidden from the app)"


@dataclass(frozen=True)
class RetentionPolicy:
    """The windows, in days, after which expired items are erased."""

    trash_days: int = 30
    history_days: int = 365
    run_days: int = 30

    def _cutoff(self, days: int, now: datetime) -> str:
        return (
            (now - timedelta(days=days))
            .astimezone(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )

    def _trash_counts(self, db: Database, cutoff: str) -> dict[str, int]:
        conn = db.connection()
        return {
            table: int(
                conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE deleted_at IS NOT NULL AND deleted_at < ?",
                    (cutoff,),
                ).fetchone()[0]
            )
            for table in SOFT_DELETE_TABLES
        }

    def _history_count(self, db: Database, cutoff: str) -> int:
        return int(
            db.connection()
            .execute("SELECT COUNT(*) FROM record_history WHERE changed_at < ?", (cutoff,))
            .fetchone()[0]
        )

    def _expired_runs(self, data_dir: Path, cutoff: str) -> Iterator[Path]:
        runs = observability_root(data_dir) / "runs"
        if not runs.is_dir():
            return
        for run_dir in sorted(runs.iterdir()):
            if not run_dir.is_dir():
                continue
            try:
                started_at = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))[
                    "started_at"
                ]
            except (OSError, ValueError, KeyError):
                continue
            if started_at < cutoff:
                yield run_dir

    def actions(
        self, db: Database, data_dir: Path, *, now: datetime | None = None
    ) -> list[RetentionAction]:
        """Describe what each rule would erase, without erasing anything."""
        moment = now or datetime.now(UTC)
        trash_cutoff = self._cutoff(self.trash_days, moment)
        history_cutoff = self._cutoff(self.history_days, moment)
        run_cutoff = self._cutoff(self.run_days, moment)
        trash = sum(self._trash_counts(db, trash_cutoff).values())
        return [
            RetentionAction(
                "deleted records",
                self.trash_days,
                trash,
                _trash_description(self.trash_days),
            ),
            RetentionAction(
                "change history",
                self.history_days,
                self._history_count(db, history_cutoff),
                f"history entries older than {self.history_days} days",
            ),
            RetentionAction(
                "observability runs",
                self.run_days,
                sum(1 for _ in self._expired_runs(data_dir, run_cutoff)),
                f"run traces older than {self.run_days} days",
            ),
        ]

    def apply(
        self, db: Database, data_dir: Path, *, now: datetime | None = None
    ) -> list[RetentionAction]:
        """Erase everything the rules cover and report the counts actually removed."""
        moment = now or datetime.now(UTC)
        trash_cutoff = self._cutoff(self.trash_days, moment)
        history_cutoff = self._cutoff(self.history_days, moment)
        run_cutoff = self._cutoff(self.run_days, moment)

        removed = 0
        with db.transaction() as conn:
            for table in SOFT_DELETE_TABLES:
                cursor = conn.execute(
                    f"DELETE FROM {table} WHERE deleted_at IS NOT NULL AND deleted_at < ?",
                    (trash_cutoff,),
                )
                removed += max(cursor.rowcount, 0)
            history_removed = max(
                conn.execute(
                    "DELETE FROM record_history WHERE changed_at < ?", (history_cutoff,)
                ).rowcount,
                0,
            )

        runs_removed = 0
        for run_dir in list(self._expired_runs(data_dir, run_cutoff)):
            shutil.rmtree(run_dir, ignore_errors=True)
            runs_removed += 1

        return [
            RetentionAction(
                "deleted records",
                self.trash_days,
                removed,
                _trash_description(self.trash_days),
            ),
            RetentionAction(
                "change history",
                self.history_days,
                history_removed,
                f"history entries older than {self.history_days} days",
            ),
            RetentionAction(
                "observability runs",
                self.run_days,
                runs_removed,
                f"run traces older than {self.run_days} days",
            ),
        ]
