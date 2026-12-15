"""The cache and the live progress feed."""

from __future__ import annotations

import json
import time

from desktop_assistant.jobs.streams import keepalive
from desktop_assistant.runtime import Runtime


def test_cache_round_trip_and_invalidation(runtime: Runtime) -> None:
    runtime.cache.set("briefing:1", {"text": "hello"}, namespace="briefing")
    assert runtime.cache.get("briefing:1") == {"text": "hello"}
    assert runtime.cache.invalidate(namespace="briefing") == 1
    assert runtime.cache.get("briefing:1") is None


def test_zero_ttl_does_not_cache(runtime: Runtime) -> None:
    runtime.cache.set("k", {"v": 1}, ttl_s=0)
    assert runtime.cache.get("k") is None


def test_expired_entries_are_dropped(runtime: Runtime) -> None:
    runtime.cache.set("k", {"v": 1}, ttl_s=60)
    runtime.services.storage.db.connection().execute(
        "UPDATE cache_entries SET expires_at = '2000-01-01T00:00:00.000Z' WHERE key = 'k'"
    )
    assert runtime.cache.get("k") is None
    assert runtime.cache.stats()["entries"] == 0


def test_get_or_set_computes_once(runtime: Runtime) -> None:
    calls = {"count": 0}

    def compute() -> dict[str, int]:
        calls["count"] += 1
        return {"value": calls["count"]}

    first = runtime.cache.get_or_set("k", compute, namespace="briefing")
    second = runtime.cache.get_or_set("k", compute, namespace="briefing")
    assert first == second == {"value": 1}
    assert calls["count"] == 1


def test_data_changes_invalidate_the_briefing_cache(runtime: Runtime) -> None:
    runtime.cache.set("briefing:today", {"text": "stale"}, namespace="briefing")
    runtime.services.tasks.create(title="new task")
    assert runtime.cache.get("briefing:today") is None


def test_hub_replays_buffered_events(runtime: Runtime) -> None:
    first = runtime.hub.publish("jobs", "job.started", {"job_id": "job_1"})
    second = runtime.hub.publish("jobs", "job.succeeded", {"job_id": "job_1"})
    subscription = runtime.hub.subscribe({"jobs"}, last_id=first.id)
    try:
        event = subscription.get(0.5)
        assert event is not None and event.id == second.id
        assert subscription.get(0.01) is None
    finally:
        runtime.hub.unsubscribe(subscription)


def test_subscription_filters_topics(runtime: Runtime) -> None:
    subscription = runtime.hub.subscribe({"job:job_2"})
    try:
        runtime.hub.publish("jobs", "job.started", {})
        runtime.hub.publish("job:job_2", "chunk", {"text": "hello"})
        event = subscription.get(0.5)
        assert event is not None and event.topic == "job:job_2"
    finally:
        runtime.hub.unsubscribe(subscription)


def test_sse_format_is_parseable(runtime: Runtime) -> None:
    event = runtime.hub.publish("jobs", "job.started", {"job_id": "job_3"})
    wire = event.to_sse().decode()
    assert wire.startswith(f"id: {event.id}\n")
    assert "event: job.started\n" in wire
    data_line = next(line for line in wire.splitlines() if line.startswith("data: "))
    assert json.loads(data_line.removeprefix("data: ")) == {"job_id": "job_3"}
    assert wire.endswith("\n\n")
    assert keepalive() == b": ping\n\n"


def test_slow_subscriber_drops_the_oldest_events(runtime: Runtime) -> None:
    subscription = runtime.hub.subscribe({"jobs"})
    try:
        for index in range(300):
            runtime.hub.publish("jobs", "job.progress", {"index": index})
        seen = []
        while (event := subscription.get(0.01)) is not None:
            seen.append(event.data["index"])
        assert len(seen) == 200
        assert seen[-1] == 299
    finally:
        runtime.hub.unsubscribe(subscription)


def test_subscription_close_wakes_the_waiter(runtime: Runtime) -> None:
    subscription = runtime.hub.subscribe({"jobs"})
    started = time.monotonic()
    subscription.close()
    assert subscription.get(0.5) is None
    assert time.monotonic() - started < 0.5
