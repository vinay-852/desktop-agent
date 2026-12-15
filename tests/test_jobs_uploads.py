"""Resumable uploads: chunks, checksums, content checks, cancellation and import."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest

from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.runtime import Runtime

JSONL = b'{"title":"a","body":"one"}\n{"title":"b","body":"two"}\n'


def wait_for(predicate, timeout: float = 8.0) -> object:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def test_resumable_upload_imports_notes(runtime: Runtime, data_dir: Path) -> None:
    runtime.runner.start()
    try:
        upload = runtime.uploads.start("work", "import.jsonl", len(JSONL))
        half = len(JSONL) // 2
        runtime.uploads.append(upload.id, 0, JSONL[:half])
        assert runtime.uploads.require(upload.id).received == half

        # Simulate a restart: reopen storage and continue at the stored offset.
        settings = runtime.settings_provider()
        reopened = Runtime.open(data_dir, lambda: settings, runtime.recorder)
        try:
            reopened.uploads.append(upload.id, half, JSONL[half:])
            completed, job = reopened.uploads.complete(upload.id)
        finally:
            reopened.close()

        assert completed.status == "completed"
        assert job.kind == "import.notes"
        wait_for(lambda: job_status(runtime, job.id) == "succeeded")
        assert {note.title for note in runtime.services.notes.list()} == {"a", "b"}
    finally:
        runtime.runner.stop()


def job_status(runtime: Runtime, job_id: str) -> str:
    return runtime.queue.require(job_id).status


def test_offset_must_match(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "a.txt", 10)
    with pytest.raises(ValidationError):
        runtime.uploads.append(upload.id, 5, b"hello")


def test_chunk_cannot_exceed_the_declared_size(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "a.txt", 4)
    with pytest.raises(ValidationError):
        runtime.uploads.append(upload.id, 0, b"too long")


def test_complete_requires_every_byte(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "a.txt", 10)
    runtime.uploads.append(upload.id, 0, b"short")
    with pytest.raises(ValidationError):
        runtime.uploads.complete(upload.id)


def test_checksum_is_verified(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "a.txt", 5, sha256="0" * 64)
    runtime.uploads.append(upload.id, 0, b"hello")
    with pytest.raises(ValidationError):
        runtime.uploads.complete(upload.id)


def test_matching_checksum_is_accepted(runtime: Runtime) -> None:
    digest = hashlib.sha256(b"hello").hexdigest()
    upload = runtime.uploads.start("work", "a.txt", 5, sha256=digest)
    runtime.uploads.append(upload.id, 0, b"hello")
    completed, _job = runtime.uploads.complete(upload.id)
    assert completed.status == "completed"


def test_content_that_lies_about_its_type_is_refused(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "photo.png", 5)
    runtime.uploads.append(upload.id, 0, b"hello")
    with pytest.raises(ValidationError, match="looks like"):
        runtime.uploads.complete(upload.id)


def test_json_extension_requires_json(runtime: Runtime) -> None:
    upload = runtime.uploads.start("work", "data.json", 5)
    runtime.uploads.append(upload.id, 0, b"hello")
    with pytest.raises(ValidationError):
        runtime.uploads.complete(upload.id)


def test_cancel_removes_the_temporary_file(runtime: Runtime, data_dir: Path) -> None:
    upload = runtime.uploads.start("work", "a.txt", 5)
    runtime.uploads.append(upload.id, 0, b"he")
    part = data_dir / "uploads" / f"{upload.id}.part"
    assert part.exists()
    cancelled = runtime.uploads.cancel(upload.id)
    assert cancelled.status == "cancelled"
    assert not part.exists()
    with pytest.raises(ValidationError):
        runtime.uploads.complete(upload.id)


def test_start_rejects_impossible_uploads(runtime: Runtime) -> None:
    with pytest.raises(ValidationError):
        runtime.uploads.start("work", "a.txt", 0)
    with pytest.raises(ValidationError):
        runtime.uploads.start("work", "a.txt", 5, sha256="not-a-checksum")
    with pytest.raises(NotFoundError):
        runtime.uploads.start("nope", "a.txt", 5)


def test_upload_size_limit_comes_from_settings(runtime: Runtime, data_dir: Path) -> None:
    from dataclasses import replace

    from desktop_assistant.jobs.uploads import UploadService

    tight = replace(runtime.settings_provider(), max_upload_bytes=4)
    service = UploadService(
        runtime.services.storage,
        runtime.services.files,
        runtime.queue,
        data_dir,
        lambda: tight,
        runtime.hub,
    )
    with pytest.raises(ValidationError):
        service.start("work", "a.txt", 5)


def test_missing_upload_is_not_found(runtime: Runtime) -> None:
    with pytest.raises(NotFoundError):
        runtime.uploads.require("upl_missing")
