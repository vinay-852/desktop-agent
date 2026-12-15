"""Workflow and memory endpoints."""

from __future__ import annotations

from pathlib import Path

from desktop_assistant.api.app import Application
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json
from support.fakes import ScriptedGateway
from test_workflows import TRANSCRIPT, meeting_router


def test_workflow_run_lifecycle(app: Application, runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    started = api_call(
        app,
        "POST",
        "/api/v1/workflows/meeting/runs",
        body={"transcript": TRANSCRIPT, "title": "Ship"},
    )
    assert started.status == 202
    run_id = as_json(started)["run_id"]
    runtime.workflows.execute(run_id)

    detail = as_json(api_call(app, "GET", f"/api/v1/workflows/runs/{run_id}"))
    assert detail["run"]["status"] == "succeeded"
    assert detail["run"]["result"]["tasks_created"]
    assert next(step["node"] for step in detail["steps"]) == "segment"

    listing = as_json(api_call(app, "GET", "/api/v1/workflows/runs?kind=meeting"))
    assert listing["count"] == 1

    replay = api_call(app, "POST", f"/api/v1/workflows/runs/{run_id}/replay")
    assert replay.status == 202
    replay_id = as_json(replay)["id"]
    comparison = as_json(
        api_call(app, "GET", f"/api/v1/workflows/runs/{run_id}/compare?with={replay_id}")
    )
    assert "differing_keys" in comparison


def test_workflow_validation(app: Application) -> None:
    assert api_call(app, "POST", "/api/v1/workflows/meeting/runs", body={}).status == 400
    assert api_call(app, "POST", "/api/v1/workflows/nope/runs", body={"x": 1}).status == 400
    assert api_call(app, "GET", "/api/v1/workflows/runs/run_missing").status == 404


def test_memory_endpoints(app: Application, runtime: Runtime) -> None:
    created = api_call(
        app,
        "POST",
        "/api/v1/memories",
        body={
            "content": "Prefers short answers",
            "kind": "preference",
            "source_type": "user",
            "confidence": 0.8,
        },
    )
    assert created.status == 201
    memory = as_json(created)
    assert memory["confidence"] == 0.8

    explained = as_json(api_call(app, "GET", f"/api/v1/memories/{memory['id']}/explain"))
    assert explained["provenance"]["source_type"] == "user"

    patched = api_call(app, "PATCH", f"/api/v1/memories/{memory['id']}", body={"confidence": 0.5})
    assert as_json(patched)["confidence"] == 0.5

    cleaned = api_call(app, "POST", "/api/v1/memories/cleanup")
    assert cleaned.status == 200

    assert api_call(app, "DELETE", f"/api/v1/memories/{memory['id']}").status == 204
    assert as_json(api_call(app, "GET", "/api/v1/memories"))["count"] == 0


def test_presentation_workflow_writes_an_artifact(
    app: Application, runtime: Runtime, data_dir: Path
) -> None:
    from test_workflows import presentation_router

    runtime.workflows._gateway = ScriptedGateway(presentation_router)
    started = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/workflows/presentation/runs",
            body={"topic": "Quarterly review", "workspace": "work", "template": "classic"},
        )
    )
    runtime.workflows.execute(started["run_id"])
    run = as_json(api_call(app, "GET", f"/api/v1/workflows/runs/{started['run_id']}"))["run"]
    assert run["status"] == "succeeded"
    artifact = Path(runtime.settings_provider().workspaces["work"]) / run["result"]["artifact_path"]
    assert artifact.exists()
