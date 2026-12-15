"""Worker threads: success, retries, dead letters, cancellation and pausing."""

from __future__ import annotations

import time
from collections.abc import Callable

from desktop_assistant.jobs.runner import JobCancelled, JobContext, JobRunner
from desktop_assistant.runtime import Runtime

TIMEOUT = 8.0


def wait_for(predicate: Callable[[], object], timeout: float = TIMEOUT) -> object:
    """Poll until ``predicate`` returns something truthy."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def test_runner_completes_a_streaming_job(runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        job = runtime.queue.enqueue("demo.stream", {"chunks": 2, "delay_s": 0})
        done = wait_for(lambda: runtime.queue.require(job.id).status == "succeeded")
        assert done
        assert runtime.queue.require(job.id).result["chunks"] == 2
    finally:
        runtime.runner.stop()


def test_runner_retries_then_succeeds(runtime: Runtime) -> None:
    attempts = {"count": 0}

    def flaky(context: JobContext) -> dict[str, object]:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient")
        return {"attempts": attempts["count"]}

    runner = JobRunner(
        runtime.queue,
        runtime.services,
        runtime.hub,
        runtime.recorder,
        runtime.settings_provider,
        handlers={"flaky": flaky},
    )
    runner.start()
    try:
        job = runtime.queue.enqueue("flaky", {}, max_attempts=3)
        wait_for(lambda: runtime.queue.require(job.id).status == "succeeded")
        assert runtime.queue.require(job.id).attempts == 2
        assert [run.status for run in runtime.queue.runs(job.id)] == ["failed", "succeeded"]
    finally:
        runner.stop()


def test_runner_dead_letters_a_permanent_failure(runtime: Runtime) -> None:
    def always_fails(context: JobContext) -> dict[str, object]:
        raise RuntimeError("permanent")

    runner = JobRunner(
        runtime.queue,
        runtime.services,
        runtime.hub,
        runtime.recorder,
        runtime.settings_provider,
        handlers={"always_fails": always_fails},
    )
    runner.start()
    try:
        job = runtime.queue.enqueue("always_fails", {}, max_attempts=2)
        wait_for(lambda: runtime.queue.require(job.id).status == "dead")
        assert runtime.queue.require(job.id).attempts == 2
        assert "permanent" in (runtime.queue.require(job.id).last_error or "")
    finally:
        runner.stop()


def test_runner_marks_an_unknown_kind_dead(runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        job = runtime.queue.enqueue("no.such.kind", {})
        wait_for(lambda: runtime.queue.require(job.id).status == "dead")
        assert "no handler" in (runtime.queue.require(job.id).last_error or "")
    finally:
        runtime.runner.stop()


def test_cancellation_stops_a_running_job(runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        job = runtime.queue.enqueue("demo.stream", {"chunks": 500, "delay_s": 0.01})
        wait_for(lambda: runtime.queue.require(job.id).status == "running")
        runtime.queue.cancel(job.id)
        wait_for(lambda: runtime.queue.require(job.id).status == "cancelled")
    finally:
        runtime.runner.stop()


def test_cancelled_handler_rolls_back(runtime: Runtime) -> None:
    def slow(context: JobContext) -> dict[str, object]:
        for _ in range(100):
            context.check_cancelled()
            time.sleep(0.01)
        return {}

    runner = JobRunner(
        runtime.queue,
        runtime.services,
        runtime.hub,
        runtime.recorder,
        runtime.settings_provider,
        handlers={"slow": slow},
    )
    runner.start()
    try:
        job = runtime.queue.enqueue("slow", {})
        wait_for(lambda: runtime.queue.require(job.id).status == "running")
        runtime.queue.cancel(job.id)
        wait_for(lambda: runtime.queue.require(job.id).status == "cancelled")
    finally:
        runner.stop()


def test_paused_kind_stays_queued_until_resumed(runtime: Runtime) -> None:
    runtime.runner.start()
    runtime.runner.pause("demo.stream")
    try:
        job = runtime.queue.enqueue("demo.stream", {"chunks": 1, "delay_s": 0})
        time.sleep(0.2)
        assert runtime.queue.require(job.id).status == "queued"
        runtime.runner.resume("demo.stream")
        wait_for(lambda: runtime.queue.require(job.id).status == "succeeded")
    finally:
        runtime.runner.stop()


def test_pausing_everything_stops_claims(runtime: Runtime) -> None:
    runtime.runner.start()
    runtime.runner.pause()
    try:
        job = runtime.queue.enqueue("demo.stream", {"chunks": 1, "delay_s": 0})
        time.sleep(0.2)
        assert runtime.queue.require(job.id).status == "queued"
        runtime.runner.resume()
        wait_for(lambda: runtime.queue.require(job.id).status == "succeeded")
    finally:
        runtime.runner.stop()


def test_cancelled_exception_is_not_a_failure(runtime: Runtime) -> None:
    def stops(context: JobContext) -> dict[str, object]:
        raise JobCancelled("stop")

    runner = JobRunner(
        runtime.queue,
        runtime.services,
        runtime.hub,
        runtime.recorder,
        runtime.settings_provider,
        handlers={"stops": stops},
    )
    runner.start()
    try:
        job = runtime.queue.enqueue("stops", {})
        wait_for(lambda: runtime.queue.require(job.id).status == "cancelled")
        assert runtime.queue.require(job.id).attempts == 1
    finally:
        runner.stop()
