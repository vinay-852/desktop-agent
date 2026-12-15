"""Durable workflows: meeting analysis, presentations, email and run lifecycle."""

from __future__ import annotations

import json
from pathlib import Path

from desktop_assistant.runtime import Runtime
from support.fakes import ScriptedGateway

TRANSCRIPT = """Omar: We need to ship the report on Friday.
Ada: I'll send the draft by Thursday.
Omar: Agreed, Friday it is. I'll sort the venue.
"""


def meeting_router(system: str, human: str) -> str:
    if "action items" in system:
        return json.dumps(
            {
                "actions": [
                    {"owner": "Ada", "action": "Send the draft", "due": "2026-12-17T00:00:00Z"},
                    {"owner": "Omar", "action": "Sort the venue", "due": ""},
                ]
            }
        )
    if "decisions" in system:
        return json.dumps({"decisions": [{"decision": "Ship on Friday", "owner": "Omar"}]})
    return "The team agreed to ship on Friday; Ada sends the draft."


def presentation_router(system: str, human: str) -> str:
    if "Critique this presentation" in system:
        score = 5
        return json.dumps({"score": score, "issues": ["add a chart"]})
    if "Revise the slides" in system:
        return json.dumps(
            {
                "title": "Quarterly review",
                "slides": [
                    {
                        "title": "Numbers",
                        "bullets": ["Revenue up"],
                        "chart": {"labels": ["Q1", "Q2"], "values": [10, 14]},
                    }
                ],
            }
        )
    if "slides" in system:
        return json.dumps(
            {
                "title": "Quarterly review",
                "slides": [{"title": "Overview", "bullets": ["A good quarter"]}],
            }
        )
    return "Summary."


def email_router(system: str, human: str) -> str:
    if "Analyse this email" in system:
        return json.dumps({"intent": "meeting request", "urgency": "normal"})
    if "Critique this reply" in system:
        return json.dumps({"score": 9, "issues": []})
    if "Draft a reply" in system:
        return "Thanks, Tuesday works for me."
    return "Thanks, Tuesday works for me."


def run(runtime: Runtime, kind: str, payload: dict) -> tuple[str, dict]:
    created = runtime.workflow_store.create(kind, payload)
    runtime.workflows._gateway = runtime.workflows._gateway
    result = runtime.workflows.execute(created.id)
    return created.id, result


def test_meeting_creates_tasks_once(runtime: Runtime, data_dir: Path) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    run_id, result = run(runtime, "meeting", {"transcript": TRANSCRIPT, "title": "Ship"})
    stored = runtime.workflow_store.require(run_id)
    assert stored.status == "succeeded"
    assert len(result["tasks_created"]) == 2
    assert result["decisions"][0]["decision"] == "Ship on Friday"
    assert runtime.services.notes.list()[0].title.startswith("Meeting notes")

    second_id, second = run(runtime, "meeting", {"transcript": TRANSCRIPT, "title": "Ship"})
    assert second["tasks_created"] == []
    assert len(runtime.services.tasks.list()) == 2
    assert runtime.workflow_store.require(second_id).status == "succeeded"


def test_parallel_branch_failure_is_partial(runtime: Runtime) -> None:
    def failing(system: str, human: str) -> str:
        if "action items" in system:
            raise RuntimeError("extractor unavailable")
        return meeting_router(system, human)

    runtime.workflows._gateway = ScriptedGateway(failing)
    run_id, result = run(runtime, "meeting", {"transcript": TRANSCRIPT})
    stored = runtime.workflow_store.require(run_id)
    assert stored.status == "succeeded"
    assert stored.partial is True
    assert result["actions"] == []
    assert result["decisions"]
    assert any("actions" in error for error in result["errors"])


def test_pause_and_resume(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    created = runtime.workflow_store.create("meeting", {"transcript": TRANSCRIPT})
    runtime.workflows.pause(created.id)
    assert runtime.workflows.execute(created.id) == {"paused": True}
    assert runtime.workflow_store.require(created.id).status == "paused"
    runtime.workflows.resume(created.id)
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    result = runtime.workflows.execute(created.id)
    assert result["tasks_created"]
    assert runtime.workflow_store.require(created.id).status == "succeeded"


def test_presentation_artifact_and_critique_loop(runtime: Runtime, data_dir: Path) -> None:
    runtime.workflows._gateway = ScriptedGateway(presentation_router)
    workspace = runtime.settings_provider().workspaces["work"]
    run_id, result = run(
        runtime,
        "presentation",
        {"topic": "Quarterly review", "workspace": "work", "template": "bold"},
    )
    assert result["revisions"] == 2
    artifact = Path(workspace) / result["artifact_path"]
    assert artifact.exists()
    html = artifact.read_text(encoding="utf-8")
    assert "<html" in html and "<svg" in html
    assert "#ff5c5c" in html  # the bold template's accent
    assert runtime.workflow_store.require(run_id).status == "succeeded"


def test_email_is_a_draft_with_warnings(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(email_router)
    message = "Please confirm. password: hunter2 and the code is 123456."
    run_id, result = run(runtime, "email", {"message": message})
    assert result["sent"] is False
    assert "password" in result["warnings"]
    assert "one-time code" in result["warnings"]
    assert "rendered" in result
    assert runtime.workflow_store.require(run_id).status == "succeeded"


def test_replay_branch_and_compare(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    original, _ = run(runtime, "meeting", {"transcript": TRANSCRIPT, "title": "Ship"})
    replay = runtime.workflows.replay(original)
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    runtime.workflows.execute(replay.id)
    assert runtime.workflow_store.require(replay.id).parent_id == original
    assert len(runtime.services.tasks.list()) == 2  # no duplicates

    branch = runtime.workflows.branch(original, {"title": "Other"})
    assert branch.parent_id == original and branch.branch_of_step is not None
    comparison = runtime.workflows.compare(original, replay.id)
    assert "left" in comparison and "right" in comparison


def test_trends_count_commitments(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    run(runtime, "meeting", {"transcript": TRANSCRIPT})
    trends = runtime.workflows.meeting_trends()
    owners = {item["owner"]: item for item in trends}
    assert owners["Ada"]["open"] == 1
    assert owners["Omar"]["open"] == 1


def test_run_streams_node_events(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    created = runtime.workflow_store.create("meeting", {"transcript": TRANSCRIPT})
    subscription = runtime.hub.subscribe({f"run:{created.id}"})
    try:
        runtime.workflows.execute(created.id)
        seen = []
        while (event := subscription.get(0.01)) is not None:
            seen.append(event.event)
        assert "run.node" in seen
    finally:
        runtime.hub.unsubscribe(subscription)
