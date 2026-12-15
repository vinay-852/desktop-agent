"""Safety endpoints: approvals, audit, alerts and data control."""

from __future__ import annotations

import json
from dataclasses import replace

from desktop_assistant.api.app import Application
from desktop_assistant.assistants import build_assistants
from desktop_assistant.llm import Gateway
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json
from support.fakes import FakeChatModel


def test_approvals_over_the_api(app: Application, runtime: Runtime) -> None:
    approval = runtime.approvals.create(
        assistant="task", action="create_task", args={"title": "From approval"}, reason="test"
    )
    listing = as_json(api_call(app, "GET", "/api/v1/approvals"))
    assert listing["count"] == 1
    approved = api_call(app, "POST", f"/api/v1/approvals/{approval.id}/approve")
    assert approved.status == 200
    assert as_json(approved)["result"]["title"] == "From approval"
    assert runtime.services.tasks.list()[0].title == "From approval"

    rejected = runtime.approvals.create(
        assistant="task", action="create_task", args={"title": "No"}, reason="test"
    )
    assert api_call(app, "POST", f"/api/v1/approvals/{rejected.id}/reject").status == 200
    assert api_call(app, "POST", f"/api/v1/approvals/{rejected.id}/approve").status == 409


def test_audit_endpoints(app: Application, runtime: Runtime) -> None:
    runtime.audit.append(actor="user", action="test.one")
    entries = as_json(api_call(app, "GET", "/api/v1/audit"))
    assert entries["count"] == 1
    assert as_json(api_call(app, "GET", "/api/v1/audit/verify"))["valid"] is True
    runtime.services.storage.db.connection().execute(
        "UPDATE audit_log SET actor = 'someone-else' WHERE seq = 1"
    )
    assert as_json(api_call(app, "GET", "/api/v1/audit/verify"))["valid"] is False


def test_alert_endpoints(app: Application, runtime: Runtime) -> None:
    runtime.alerts.check_spend(9.0, 5.0)
    alerts = as_json(api_call(app, "GET", "/api/v1/alerts"))
    assert alerts["count"] == 1
    alert_id = alerts["items"][0]["id"]
    assert api_call(app, "POST", f"/api/v1/alerts/{alert_id}/ack").status == 204
    assert as_json(api_call(app, "GET", "/api/v1/alerts"))["count"] == 0


def test_data_summary_export_and_delete(app: Application, runtime: Runtime) -> None:
    runtime.services.tasks.create(title="Export me")
    summary = as_json(api_call(app, "GET", "/api/v1/data/summary"))
    assert summary["counts"]["tasks"] == 1
    export = as_json(api_call(app, "GET", "/api/v1/data/export"))
    assert export["tables"]["tasks"][0]["title"] == "Export me"

    assert api_call(app, "POST", "/api/v1/data/delete", body={"confirm": "no"}).status == 400
    deleted = api_call(app, "POST", "/api/v1/data/delete", body={"confirm": "DELETE EVERYTHING"})
    assert deleted.status == 200
    assert as_json(deleted)["verification"]["tables_empty"] is True


def test_assistant_dry_run_over_the_api(app: Application, runtime: Runtime) -> None:
    settings = replace(
        runtime.settings_provider(),
        default_model="primary",
        llm_retries=0,
        model_fallbacks=[],
        require_approval=[],
        assistant_limits={},
    )
    runtime.models.add("primary", "openai", "fake", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    fake = FakeChatModel(
        responses=[
            json.dumps({"action": "create_task", "args": {"title": "Would create"}}),
            json.dumps({"reply": "Dry run complete."}),
        ]
    )
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: fake,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    runtime.assistants = build_assistants(gateway, runtime.services, lambda: settings)
    reply = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/assistants/task/messages",
            body={"message": "add a task", "dry_run": True},
        )
    )
    assert reply["dry_run"][0]["action"] == "create_task"
    assert runtime.services.tasks.list() == []
