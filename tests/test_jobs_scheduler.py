"""Schedules: one-off, repeating, clock changes and missed-work policies."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.runtime import Runtime


def test_one_off_fires_once_and_disables_itself(runtime: Runtime) -> None:
    schedule = runtime.scheduler.create("reminder", {"text": "stand up"}, at="2026-01-01T00:00:00Z")
    fired = runtime.scheduler.tick(now="2026-01-01T00:00:01Z")
    assert [job.kind for job in fired] == ["reminder"]
    after = runtime.scheduler.require(schedule.id)
    assert after.enabled is False
    assert after.last_run_at is not None
    assert runtime.scheduler.tick(now="2026-01-02T00:00:00Z") == []


def test_repeating_schedule_advances_to_the_next_occurrence(runtime: Runtime) -> None:
    schedule = runtime.scheduler.create(
        "briefing.daily",
        {"timezone": "UTC"},
        at="2026-01-01T07:00:00Z",
        rule={"freq": "daily", "timezone": "UTC"},
        now="2026-01-01T00:00:00Z",
    )
    assert runtime.scheduler.require(schedule.id).next_run_at == "2026-01-01T07:00:00.000Z"
    assert len(runtime.scheduler.tick(now="2026-01-01T07:00:01Z")) == 1
    after = runtime.scheduler.require(schedule.id)
    assert after.next_run_at == "2026-01-02T07:00:00.000Z"
    assert after.enabled is True
    assert runtime.scheduler.tick(now="2026-01-01T12:00:00Z") == []
    assert len(runtime.scheduler.tick(now="2026-01-02T07:00:01Z")) == 1


def test_weekly_schedule_keeps_local_time_across_a_clock_change(runtime: Runtime) -> None:
    runtime.scheduler.create(
        "reminder",
        {"text": "stand-up"},
        at="2026-03-22T07:00:00Z",
        rule={"freq": "weekly", "timezone": "Europe/London"},
        timezone="Europe/London",
        now="2026-03-22T00:00:00Z",
    )
    runtime.scheduler.tick(now="2026-03-23T00:00:00Z")
    schedules = runtime.scheduler.list()
    assert schedules[0].next_run_at == "2026-03-29T06:00:00.000Z"


def test_drop_policy_skips_work_missed_while_off(runtime: Runtime) -> None:
    runtime.scheduler.create(
        "reminder",
        {"text": "late"},
        at="2026-01-01T00:00:00Z",
        catch_up="drop",
    )
    fired = runtime.scheduler.tick(now="2026-01-01T00:10:00Z")
    assert fired == []
    assert runtime.scheduler.list()[0].enabled is False


def test_run_late_policy_runs_once_when_late(runtime: Runtime) -> None:
    runtime.scheduler.create(
        "reminder", {"text": "late"}, at="2026-01-01T00:00:00Z", catch_up="run_late"
    )
    fired = runtime.scheduler.tick(now="2026-01-01T00:10:00Z")
    assert [job.kind for job in fired] == ["reminder"]


def test_merge_policy_marks_the_missed_run(runtime: Runtime) -> None:
    runtime.scheduler.create(
        "briefing.daily",
        {"timezone": "UTC"},
        at="2026-01-01T00:00:00Z",
        catch_up="merge",
    )
    fired = runtime.scheduler.tick(now="2026-01-01T00:10:00Z")
    assert len(fired) == 1
    assert runtime.queue.require(fired[0].id).payload["missed"] is True


def test_run_now_enqueues_without_moving_the_next_run(runtime: Runtime) -> None:
    schedule = runtime.scheduler.create(
        "reminder", {"text": "now"}, at="2026-01-01T00:00:00Z", rule=None
    )
    job = runtime.scheduler.run_now(schedule.id)
    assert job.kind == "reminder"
    after = runtime.scheduler.require(schedule.id)
    assert after.next_run_at == "2026-01-01T00:00:00.000Z"
    assert after.last_run_at is not None


def test_delete_and_unknown_schedule(runtime: Runtime) -> None:
    schedule = runtime.scheduler.create("reminder", {}, at="2026-01-01T00:00:00Z")
    runtime.scheduler.delete(schedule.id)
    with pytest.raises(NotFoundError):
        runtime.scheduler.require(schedule.id)
    with pytest.raises(NotFoundError):
        runtime.scheduler.delete(schedule.id)


def test_schedule_validation(runtime: Runtime) -> None:
    with pytest.raises(ValidationError):
        runtime.scheduler.create("reminder", {}, at=None, rule=None)
    with pytest.raises(ValidationError):
        runtime.scheduler.create("reminder", {}, at="not-a-date")
    with pytest.raises(ValidationError):
        runtime.scheduler.create("reminder", {}, at="2026-01-01T00:00:00Z", catch_up="sometimes")
    with pytest.raises(ValidationError):
        runtime.scheduler.create("reminder", {}, at="2026-01-01T00:00:00Z", rule={"freq": "hourly"})
