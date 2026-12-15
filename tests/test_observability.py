"""Tests for the run recorder, its events, spans, summary and file permissions."""

from __future__ import annotations

import json
import stat
import threading
from pathlib import Path
from typing import Any

import pytest

from desktop_assistant.observability import NullRecorder, Recorder, latest_run_id
from desktop_assistant.observability.run import EVENTS_FILE, RUN_META_FILE, SUMMARY_FILE
from support.mocks import FakeClock

THREADS = 8
EVENTS_PER_THREAD = 25


def _events(recorder: Recorder) -> list[dict[str, Any]]:
    """Return the parsed events of ``recorder``'s run."""
    run_dir = recorder.run_dir
    assert run_dir is not None
    text = (run_dir / EVENTS_FILE).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_a_fresh_recorder_writes_nothing_until_the_first_event(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    assert recorder.run_id is None
    assert recorder.run_dir is None
    assert not (data_dir / "observability").exists()

    recorder.record("first")

    assert recorder.run_dir is not None
    assert recorder.run_dir.is_dir()


def test_events_are_json_lines_with_an_increasing_sequence(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    recorder.record("one")
    recorder.record("two", status="error", cost_usd=0.5)

    events = _events(recorder)
    assert [event["seq"] for event in events] == [1, 2]
    assert {event["run_id"] for event in events} == {recorder.run_id}
    assert all(event["ts"].endswith("Z") for event in events)
    assert (events[0]["name"], events[0]["status"]) == ("one", "ok")
    assert (events[1]["name"], events[1]["status"]) == ("two", "error")
    assert events[1]["cost_usd"] == 0.5
    assert "duration_ms" not in events[0]


def test_a_span_records_its_duration_from_the_injected_clock(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    fake_clock.advance(1.0)

    with recorder.span("work"):
        fake_clock.advance(0.25)

    event = _events(recorder)[0]
    assert event["name"] == "work"
    assert event["duration_ms"] == 250.0
    assert event["status"] == "ok"


def test_a_span_accumulates_the_cost_it_is_given(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    with recorder.span("call") as span:
        span.add_cost(0.0002)
        span.add_cost(0.0003)

    assert _events(recorder)[0]["cost_usd"] == pytest.approx(0.0005)
    assert recorder.total_cost_usd == pytest.approx(0.0005)


def test_a_raising_span_records_an_error_and_reraises_the_same_exception(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    boom = RuntimeError("boom")

    with pytest.raises(RuntimeError) as excinfo, recorder.span("work"):
        raise boom

    assert excinfo.value is boom
    event = _events(recorder)[0]
    assert event["status"] == "error"
    assert event["attrs"]["error"] == "RuntimeError"


def test_a_span_attribute_named_status_is_kept_as_an_attribute(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    with recorder.span("work", status="custom"):
        pass

    event = _events(recorder)[0]
    assert event["status"] == "ok"
    assert event["attrs"]["status"] == "custom"


def test_a_span_attribute_named_cost_usd_is_kept_as_an_attribute(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    with recorder.span("work", cost_usd=9.99):
        pass

    event = _events(recorder)[0]
    assert "cost_usd" not in event
    assert event["attrs"]["cost_usd"] == 9.99


def test_close_writes_a_summary(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    recorder.record("ok-event")
    recorder.record("bad-event", status="error")
    fake_clock.advance(0.5)

    recorder.close()

    run_dir = recorder.run_dir
    assert run_dir is not None
    summary = json.loads((run_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
    assert summary["run_id"] == recorder.run_id
    assert summary["event_count"] == 3
    assert summary["status_counts"] == {"ok": 2, "error": 1}
    assert summary["errors"] == 1
    assert summary["total_cost_usd"] == 0.0
    assert summary["total_duration_ms"] == 500.0


def test_close_is_idempotent(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    recorder.record("one")

    recorder.close()
    recorder.close()

    finished = [event for event in _events(recorder) if event["name"] == "run.finished"]
    assert len(finished) == 1


def test_the_latest_pointer_names_the_run(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    recorder.record("one")

    assert latest_run_id(data_dir) == recorder.run_id
    pointer = (data_dir / "observability" / "latest").read_text(encoding="utf-8").strip()
    assert pointer == recorder.run_id


def test_the_run_directory_and_its_files_are_private(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)
    recorder.record("one")
    recorder.close()

    run_dir = recorder.run_dir
    assert run_dir is not None
    assert stat.S_IMODE(run_dir.stat().st_mode) == 0o700
    for name in (RUN_META_FILE, EVENTS_FILE, SUMMARY_FILE):
        assert stat.S_IMODE((run_dir / name).stat().st_mode) == 0o600


def test_a_disabled_recorder_writes_nothing(data_dir: Path, fake_clock: FakeClock) -> None:
    recorder = Recorder(data_dir, enabled=False, clock=fake_clock)

    assert recorder.record("one") is None
    recorder.close()

    assert recorder.event_count == 0
    assert recorder.total_cost_usd == 0.0
    assert not (data_dir / "observability").exists()


def test_the_null_recorder_writes_nothing(data_dir: Path) -> None:
    recorder = NullRecorder()

    assert recorder.record("one") is None
    recorder.close()

    assert recorder.event_count == 0
    assert recorder.total_cost_usd == 0.0
    assert recorder.run_dir is None
    assert not (data_dir / "observability").exists()


def test_concurrent_records_produce_a_gap_free_sequence(
    data_dir: Path, fake_clock: FakeClock
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    def work() -> None:
        for _ in range(EVENTS_PER_THREAD):
            recorder.record("thread-event")

    workers = [threading.Thread(target=work) for _ in range(THREADS)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    events = _events(recorder)
    assert len(events) == THREADS * EVENTS_PER_THREAD
    assert [event["seq"] for event in events] == list(range(1, THREADS * EVENTS_PER_THREAD + 1))
    assert recorder.event_count == THREADS * EVENTS_PER_THREAD


def test_attributes_with_a_sensitive_key_are_redacted(
    data_dir: Path, fake_clock: FakeClock, dummy_key: str
) -> None:
    recorder = Recorder(data_dir, clock=fake_clock)

    recorder.record("one", api_key=dummy_key, note=f"key {dummy_key}")

    event = _events(recorder)[0]
    assert event["attrs"]["api_key"] == "***"
    assert event["attrs"]["note"] == "key ***"
    assert dummy_key not in json.dumps(event)
