"""The durable job queue: claiming, retries, dead letters and recovery."""

from __future__ import annotations

import pytest

from desktop_assistant.runtime import Runtime


def _force_expired(runtime: Runtime, job_id: str) -> None:
    runtime.services.storage.db.connection().execute(
        "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00.000Z' WHERE id = ?",
        (job_id,),
    )


def test_claim_takes_one_job_and_counts_the_attempt(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {"chunks": 1})
    claimed = runtime.queue.claim("w1")
    assert claimed is not None and claimed.id == job.id
    assert claimed.status == "running"
    assert claimed.attempts == 1
    assert claimed.worker_id == "w1"
    assert runtime.queue.claim("w2") is None


def test_priority_wins_over_arrival(runtime: Runtime) -> None:
    runtime.queue.enqueue("demo.stream", {"name": "low"}, priority=0)
    high = runtime.queue.enqueue("demo.stream", {"name": "high"}, priority=9)
    claimed = runtime.queue.claim("w1")
    assert claimed is not None and claimed.id == high.id


def test_complete_records_result_and_attempt(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    runtime.queue.claim("w1")
    done = runtime.queue.complete(job.id, {"chunks": 3})
    assert done.status == "succeeded"
    assert done.result == {"chunks": 3}
    assert done.progress == 1.0
    runs = runtime.queue.runs(job.id)
    assert [run.status for run in runs] == ["succeeded"]
    assert runs[0].duration_ms is not None


def test_failure_requeues_with_backoff(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    runtime.queue.claim("w1")
    failed = runtime.queue.fail(job.id, "boom")
    assert failed.status == "queued"
    assert failed.last_error == "boom"
    assert failed.run_at > failed.created_at
    assert [run.status for run in runtime.queue.runs(job.id)] == ["failed"]


def test_job_goes_dead_after_max_attempts(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {}, max_attempts=1)
    runtime.queue.claim("w1")
    dead = runtime.queue.fail(job.id, "always")
    assert dead.status == "dead"
    assert dead.last_error == "always"
    assert runtime.queue.stats()["counts"]["dead"] == 1


def test_cancel_queued_job(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    cancelled = runtime.queue.cancel(job.id)
    assert cancelled.status == "cancelled"
    assert runtime.queue.claim("w1") is None


def test_cancel_running_job_requests_stop(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    runtime.queue.claim("w1")
    requested = runtime.queue.cancel(job.id)
    assert requested.status == "running"
    assert runtime.queue.is_cancel_requested(job.id) is True
    stopped = runtime.queue.mark_cancelled(job.id)
    assert stopped.status == "cancelled"


def test_expired_lease_is_recovered(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    runtime.queue.claim("dead-worker")
    _force_expired(runtime, job.id)
    recovered = runtime.queue.recover_expired()
    assert recovered == [job.id]
    assert runtime.queue.require(job.id).status == "queued"
    assert runtime.queue.require(job.id).last_error == "worker lease expired"


def test_idempotency_key_returns_the_first_job(runtime: Runtime) -> None:
    first = runtime.queue.enqueue("demo.stream", {}, idempotency_key="upload:1")
    second = runtime.queue.enqueue("demo.stream", {}, idempotency_key="upload:1")
    assert first.id == second.id
    assert runtime.queue.stats()["total"] == 1


def test_retry_puts_a_dead_job_back(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {}, max_attempts=1)
    runtime.queue.claim("w1")
    runtime.queue.fail(job.id, "nope")
    requeued = runtime.queue.retry(job.id)
    assert requeued.status == "queued"
    assert requeued.attempts == 0
    assert requeued.last_error is None
    with pytest.raises(ValueError):
        runtime.queue.retry(requeued.id)


def test_list_filters_and_stats(runtime: Runtime) -> None:
    runtime.queue.enqueue("demo.stream", {"name": "a"})
    runtime.queue.enqueue("import.notes", {"name": "b"})
    assert len(runtime.queue.list(kind="import.notes")) == 1
    assert runtime.queue.stats()["counts"]["queued"] == 2
    with pytest.raises(ValueError):
        runtime.queue.list(status="imaginary")


def test_claim_can_exclude_paused_kinds(runtime: Runtime) -> None:
    paused = runtime.queue.enqueue("demo.stream", {})
    other = runtime.queue.enqueue("reminder", {"text": "hi"})
    claimed = runtime.queue.claim("w1", exclude_kinds=("demo.stream",))
    assert claimed is not None and claimed.id == other.id
    assert runtime.queue.require(paused.id).status == "queued"


def test_progress_is_stored(runtime: Runtime) -> None:
    job = runtime.queue.enqueue("demo.stream", {})
    runtime.queue.claim("w1")
    runtime.queue.update_progress(job.id, 0.5, "halfway")
    assert runtime.queue.require(job.id).progress == 0.5
