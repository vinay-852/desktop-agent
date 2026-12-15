"""The background-work endpoints: jobs, queue, streams, uploads, schedules, briefing."""

from __future__ import annotations

import json
import time

from desktop_assistant.api.app import Application, StreamResponse
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json

JSONL = b'{"title":"imported a","body":"one"}\n{"title":"imported b","body":"two"}\n'


def wait_for(predicate, timeout: float = 8.0) -> object:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def test_jobs_can_be_listed_read_cancelled_and_retried(app: Application, runtime: Runtime) -> None:
    job = runtime.queue.enqueue("reminder", {"text": "later"})
    listing = as_json(api_call(app, "GET", "/api/v1/jobs"))
    assert [item["id"] for item in listing["items"]] == [job.id]

    detail = as_json(api_call(app, "GET", f"/api/v1/jobs/{job.id}"))
    assert detail["job"]["kind"] == "reminder"
    assert detail["runs"] == []

    cancelled = as_json(api_call(app, "POST", f"/api/v1/jobs/{job.id}/cancel"))
    assert cancelled["status"] == "cancelled"

    requeued = as_json(api_call(app, "POST", f"/api/v1/jobs/{job.id}/retry"))
    assert requeued["status"] == "queued"

    assert api_call(app, "GET", "/api/v1/jobs/job_missing").status == 404


def test_queue_state_pause_and_resume(app: Application, runtime: Runtime) -> None:
    state = as_json(api_call(app, "GET", "/api/v1/queue"))
    assert state["paused"] is False
    assert state["workers"] == 1

    paused = as_json(api_call(app, "POST", "/api/v1/queue/pause", body={"kind": "demo.stream"}))
    assert paused["paused_kinds"] == ["demo.stream"]
    assert runtime.runner.paused_kinds == {"demo.stream"}

    resumed = as_json(api_call(app, "POST", "/api/v1/queue/resume", body={"kind": "demo.stream"}))
    assert resumed["paused_kinds"] == []


def test_stream_endpoint_and_sse_replay(app: Application, runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        started = api_call(app, "POST", "/api/v1/streams", body={"chunks": 2, "delay_s": 0})
        assert started.status == 202
        payload = as_json(started)
        job_id = payload["job_id"]
        assert payload["events_url"] == f"/api/v1/jobs/{job_id}/events"
        wait_for(lambda: runtime.queue.require(job_id).status == "succeeded")

        stream = api_call(app, "GET", payload["events_url"])
        assert isinstance(stream, StreamResponse)
        assert stream.headers["Content-Type"].startswith("text/event-stream")
        wire = b"".join(stream.events).decode()
        assert "event: chunk" in wire
        assert "event: job.status" in wire
        assert '"status":"succeeded"' in wire
    finally:
        runtime.runner.stop()


def test_closing_the_stream_cancels_the_job(app: Application, runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        started = as_json(
            api_call(app, "POST", "/api/v1/streams", body={"chunks": 500, "delay_s": 0.01})
        )
        stream = api_call(app, "GET", started["events_url"])
        assert isinstance(stream, StreamResponse)
        iterator = stream.events
        next(iterator)  # read one event, then hang up
        iterator.close()
        wait_for(lambda: runtime.queue.require(started["job_id"]).status == "cancelled")
    finally:
        runtime.runner.stop()


def test_global_event_feed_returns_sse(app: Application, runtime: Runtime) -> None:
    stream = api_call(app, "GET", "/api/v1/events")
    assert isinstance(stream, StreamResponse)
    iterator = stream.events
    try:
        first = next(iterator)
        assert b": ping" in first or b"event:" in first
    finally:
        iterator.close()


def test_resumable_upload_over_the_api(app: Application, runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        started = api_call(
            app,
            "POST",
            "/api/v1/uploads",
            body={"workspace": "work", "path": "notes.jsonl", "size": len(JSONL)},
        )
        assert started.status == 201
        upload = as_json(started)
        assert started.headers["Location"] == f"/api/v1/uploads/{upload['id']}"

        half = len(JSONL) // 2
        first = api_call(
            app,
            "PUT",
            f"/api/v1/uploads/{upload['id']}?offset=0",
            raw=JSONL[:half],
        )
        assert as_json(first)["received"] == half
        second = api_call(
            app,
            "PUT",
            f"/api/v1/uploads/{upload['id']}?offset={half}",
            raw=JSONL[half:],
        )
        assert as_json(second)["received"] == len(JSONL)

        completed = api_call(app, "POST", f"/api/v1/uploads/{upload['id']}/complete")
        assert completed.status == 201
        body = as_json(completed)
        assert body["upload"]["status"] == "completed"
        assert body["job"]["kind"] == "import.notes"
        wait_for(lambda: runtime.queue.require(body["job"]["id"]).status == "succeeded")
        notes = as_json(api_call(app, "GET", "/api/v1/notes"))
        assert {item["title"] for item in notes["items"]} == {"imported a", "imported b"}
    finally:
        runtime.runner.stop()


def test_upload_errors_over_the_api(app: Application) -> None:
    bad = api_call(app, "POST", "/api/v1/uploads", body={"workspace": "work", "path": "a"})
    assert bad.status == 400
    missing = api_call(app, "GET", "/api/v1/uploads/upl_missing")
    assert missing.status == 404


def test_schedule_endpoints(app: Application, runtime: Runtime) -> None:
    created = api_call(
        app,
        "POST",
        "/api/v1/schedules",
        body={
            "kind": "reminder",
            "payload": {"text": "stand up"},
            "at": "2030-01-01T09:00:00Z",
            "rule": {"freq": "daily", "timezone": "UTC"},
            "timezone": "UTC",
        },
    )
    assert created.status == 201
    schedule = as_json(created)
    assert schedule["next_run_at"] == "2030-01-01T09:00:00.000Z"

    listing = as_json(api_call(app, "GET", "/api/v1/schedules"))
    assert [item["id"] for item in listing["items"]] == [schedule["id"]]

    fired = api_call(app, "POST", f"/api/v1/schedules/{schedule['id']}/run")
    assert fired.status == 202
    assert as_json(fired)["kind"] == "reminder"

    assert api_call(app, "DELETE", f"/api/v1/schedules/{schedule['id']}").status == 204
    assert api_call(app, "DELETE", f"/api/v1/schedules/{schedule['id']}").status == 404


def test_briefing_is_cached_and_invalidated(app: Application, runtime: Runtime) -> None:
    first = as_json(api_call(app, "GET", "/api/v1/briefing?tz=UTC"))
    assert "Briefing for" in first["text"]
    assert runtime.cache.stats()["entries"] == 1

    api_call(app, "POST", "/api/v1/tasks", body={"title": "something new"})
    assert runtime.cache.stats()["entries"] == 0

    second = as_json(api_call(app, "GET", "/api/v1/briefing?tz=UTC"))
    assert second["open_tasks"] >= 1


def test_cache_endpoints(app: Application, runtime: Runtime) -> None:
    runtime.cache.set("briefing:x", {"text": "cached"}, namespace="briefing")
    assert as_json(api_call(app, "GET", "/api/v1/cache"))["entries"] == 1
    removed = as_json(api_call(app, "DELETE", "/api/v1/cache?namespace=briefing"))
    assert removed["removed"] == 1
    assert api_call(app, "DELETE", "/api/v1/cache").status == 400


def test_job_events_for_a_missing_job_is_404(app: Application) -> None:
    assert api_call(app, "GET", "/api/v1/jobs/job_missing/events").status == 404


def test_stream_validation(app: Application) -> None:
    bad = api_call(app, "POST", "/api/v1/streams", body={"chunks": 0})
    assert bad.status == 400
    unknown = api_call(app, "POST", "/api/v1/streams", body={"colour": "red"})
    assert unknown.status == 400
    assert json.loads(unknown.body)["error"]["code"] == "unknown_field"


def test_api_stays_responsive_while_a_job_runs(app: Application, runtime: Runtime) -> None:
    runtime.runner.start()
    try:
        api_call(app, "POST", "/api/v1/streams", body={"chunks": 200, "delay_s": 0.01})
        wait_for(
            lambda: any(job.status == "running" for job in runtime.queue.list(status="running"))
        )
        started = time.monotonic()
        health = api_call(app, "GET", "/api/v1/health")
        elapsed = time.monotonic() - started
        assert health.status == 200
        assert elapsed < 1.0
    finally:
        runtime.runner.stop()


def test_only_one_job_runs_when_one_worker_is_configured(
    app: Application, runtime: Runtime
) -> None:
    runtime.runner.start()
    try:
        for _ in range(3):
            api_call(app, "POST", "/api/v1/streams", body={"chunks": 100, "delay_s": 0.01})
        time.sleep(0.2)
        running = runtime.queue.list(status="running")
        assert len(running) == 1
        assert runtime.queue.stats()["counts"]["queued"] == 2
    finally:
        runtime.runner.stop()
