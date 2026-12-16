"""Resumable uploads that are checked before they become files.

A client opens an upload, sends chunks at explicit offsets, and completes it. Completion
verifies the size and optional checksum, sniffs the content against the declared type,
and only then moves the bytes into the workspace. A cancelled upload leaves nothing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from desktop_assistant.config import Settings
from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.jobs.models import Upload
from desktop_assistant.jobs.queue import JobQueue
from desktop_assistant.jobs.streams import EventHub
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.services.files import FileService
from desktop_assistant.storage import Storage

SNIFF_BYTES = 512
EXPECTED_FAMILIES: dict[str, str] = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".pdf": "pdf",
    ".zip": "zip",
    ".gz": "gzip",
    ".json": "json",
    ".jsonl": "json",
    ".ndjson": "json",
    ".txt": "text",
    ".md": "text",
    ".csv": "text",
}
IMPORT_SUFFIXES = (".json", ".jsonl", ".ndjson")


def _family(head: bytes) -> str:
    """Classify a file from its first bytes."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"\x1f\x8b"):
        return "gzip"
    if head.lstrip()[:1] in (b"{", b"["):
        return "json"
    return "text" if b"\x00" not in head else "binary"


def _check_content(path: Path, declared_type: str, suffix: str = "") -> str:
    """Refuse a file whose bytes do not match its name or declared type."""
    with path.open("rb") as handle:
        head = handle.read(SNIFF_BYTES)
    family = _family(head)
    expected = EXPECTED_FAMILIES.get(suffix.lower())
    if expected is not None and family != expected:
        raise ValidationError(f"content looks like {family}, not {expected}", field="path")
    media = declared_type.split(";")[0].strip().lower()
    if media.startswith("text/") and family not in ("text", "json"):
        raise ValidationError(f"content is not text (looks like {family})", field="content_type")
    if media == "application/json" and family != "json":
        raise ValidationError("content is not JSON", field="content_type")
    return family


class UploadService:
    """Open, append to, complete and cancel resumable uploads."""

    def __init__(
        self,
        storage: Storage,
        files: FileService,
        queue: JobQueue,
        data_dir: Path,
        settings_provider: Callable[[], Settings] | None = None,
        hub: EventHub | None = None,
    ) -> None:
        """Bind uploads to storage, the workspace service and the job queue."""
        self._storage = storage
        self._files = files
        self._queue = queue
        self._data_dir = Path(data_dir)
        self._settings = settings_provider or (lambda: Settings(data_dir=self._data_dir))
        self._hub = hub

    def start(
        self,
        workspace: str,
        path: str,
        size: int,
        *,
        sha256: str | None = None,
        content_type: str = "",
    ) -> Upload:
        """Open an upload and reserve a private temporary file for it."""
        limit = self._settings().max_upload_bytes
        if not isinstance(size, int) or isinstance(size, bool) or not 1 <= size <= limit:
            raise ValidationError(f"size must be between 1 and {limit}", field="size")
        if sha256 is not None and (
            len(sha256) != 64 or any(char not in "0123456789abcdefABCDEF" for char in sha256)
        ):
            raise ValidationError("sha256 must be 64 hexadecimal characters", field="sha256")
        target = self._files.resolve(workspace, path)  # validates workspace and path
        if not str(path).strip() or target.is_dir():
            raise ValidationError("path must name a file", field="path")
        upload_id = f"upl_{uuid4().hex[:16]}"
        part = self._part_path(upload_id)
        part.parent.mkdir(parents=True, exist_ok=True)
        part.parent.chmod(0o700)
        part.touch(mode=0o600, exist_ok=True)
        now = utc_now_iso()
        with self._storage.db.transaction() as conn:
            conn.execute(
                "INSERT INTO uploads (id, workspace, path, declared_size, sha256, received, "
                "status, content_type, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 0, 'open', ?, ?, ?)",
                (upload_id, workspace, path, size, sha256, content_type, now, now),
            )
        upload = self.require(upload_id)
        self._publish("upload.started", upload)
        return upload

    def append(self, upload_id: str, offset: int, chunk: bytes) -> Upload:
        """Write one chunk at ``offset``; the offset must match what was received."""
        upload = self.require(upload_id)
        if upload.status != "open":
            raise ValidationError(f"upload is {upload.status}", field="status")
        if offset != upload.received:
            raise ValidationError(f"offset must be {upload.received}", field="offset")
        if not chunk:
            raise ValidationError("chunk must not be empty", field="content")
        if upload.received + len(chunk) > upload.declared_size:
            raise ValidationError("chunk would exceed the declared size", field="content")
        with self._part_path(upload_id).open("r+b") as handle:
            handle.seek(offset)
            handle.write(chunk)
            handle.flush()
        received = upload.received + len(chunk)
        with self._storage.db.transaction() as conn:
            conn.execute(
                "UPDATE uploads SET received = ?, updated_at = ? WHERE id = ?",
                (received, utc_now_iso(), upload_id),
            )
        updated = self.require(upload_id)
        self._publish("upload.progress", updated)
        return updated

    def complete(self, upload_id: str) -> tuple[Upload, Any]:
        """Verify the upload, move it into the workspace and queue its import."""
        upload = self.require(upload_id)
        if upload.status != "open":
            raise ValidationError(f"upload is {upload.status}", field="status")
        if upload.received != upload.declared_size:
            raise ValidationError(
                f"received {upload.received} of {upload.declared_size} bytes", field="size"
            )
        part = self._part_path(upload_id)
        digest = _sha256(part)
        if upload.sha256 and digest.lower() != upload.sha256.lower():
            raise ValidationError("checksum does not match the uploaded content", field="sha256")
        _check_content(part, upload.content_type, Path(upload.path).suffix)
        metadata = self._files.adopt(upload.workspace, upload.path, part)
        now = utc_now_iso()
        with self._storage.db.transaction() as conn:
            conn.execute(
                "UPDATE uploads SET status = 'completed', completed_at = ?, updated_at = ? "
                "WHERE id = ?",
                (now, now, upload_id),
            )
        completed = self.require(upload_id)
        self._publish("upload.completed", completed)
        kind = (
            "import.notes"
            if Path(upload.path).suffix.lower() in IMPORT_SUFFIXES
            else "file.process"
        )
        job = self._queue.enqueue(
            kind,
            {
                "workspace": upload.workspace,
                "path": upload.path,
                "size": metadata["size"],
                "upload_id": upload_id,
            },
            priority=5,
            idempotency_key=f"upload:{upload_id}",
        )
        return completed, job

    def cancel(self, upload_id: str) -> Upload:
        """Abandon an open upload and delete its temporary file."""
        upload = self.require(upload_id)
        if upload.status == "completed":
            raise ValidationError("a completed upload cannot be cancelled", field="status")
        with self._storage.db.transaction() as conn:
            conn.execute(
                "UPDATE uploads SET status = 'cancelled', updated_at = ? WHERE id = ?",
                (utc_now_iso(), upload_id),
            )
        self._part_path(upload_id).unlink(missing_ok=True)
        cancelled = self.require(upload_id)
        self._publish("upload.cancelled", cancelled)
        return cancelled

    def get(self, upload_id: str) -> Upload | None:
        """Return one upload or ``None``."""
        row = (
            self._storage.db.connection()
            .execute("SELECT * FROM uploads WHERE id = ?", (upload_id,))
            .fetchone()
        )
        return None if row is None else self._upload(row)

    def require(self, upload_id: str) -> Upload:
        """Return one upload or raise ``NotFoundError``."""
        upload = self.get(upload_id)
        if upload is None:
            raise NotFoundError("upload", upload_id)
        return upload

    def _part_path(self, upload_id: str) -> Path:
        return self._data_dir / "uploads" / f"{upload_id}.part"

    def _publish(self, event: str, upload: Upload) -> None:
        if self._hub is not None:
            self._hub.publish(
                f"upload:{upload.id}",
                event,
                {
                    "upload_id": upload.id,
                    "status": upload.status,
                    "received": upload.received,
                    "declared_size": upload.declared_size,
                },
            )
            self._hub.publish("uploads", event, {"upload_id": upload.id, "status": upload.status})

    @staticmethod
    def _upload(row: Any) -> Upload:
        return Upload(
            id=row["id"],
            workspace=row["workspace"],
            path=row["path"],
            declared_size=row["declared_size"],
            sha256=row["sha256"],
            received=row["received"],
            status=row["status"],
            content_type=row["content_type"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
        )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()
