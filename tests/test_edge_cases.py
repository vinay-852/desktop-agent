"""Edge cases found by reviewing the code and the libraries' known failure modes."""

from __future__ import annotations

import json
import socket
from dataclasses import replace
from pathlib import Path

import pytest

from desktop_assistant.api.app import Application
from desktop_assistant.api.server import ApiServer
from desktop_assistant.errors import ValidationError
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json
from support.fakes import FakeChatModel, ScriptedGateway
from test_workflows import TRANSCRIPT, meeting_router


def _raw(host: str, port: int, request: bytes) -> bytes:
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(request)
        data = b""
        while chunk := sock.recv(4096):
            data += chunk
    return data


def test_http_framing_rejects_malformed_lengths(app: Application) -> None:
    server = ApiServer(app, "127.0.0.1", 0).start()
    try:
        host, port = server.url.removeprefix("http://").split(":")
        base = (
            f"POST /api/v1/tasks HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            "Authorization: Bearer test-token-not-real\r\n"
            "Content-Type: application/json\r\n"
        )
        for framing in (
            "Content-Length: -1\r\n\r\n",
            "Content-Length: abc\r\n\r\n",
            "Content-Length: 1\r\nContent-Length: 2\r\n\r\n{}",
            "Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        ):
            response = _raw(host, int(port), (base + framing).encode())
            assert b" 400 " in response, framing
    finally:
        server.stop()


def test_partial_index_scan_does_not_delete_other_documents(
    runtime: Runtime, data_dir: Path
) -> None:
    work = data_dir / "work"
    (work / "sub").mkdir(parents=True, exist_ok=True)
    (work / "a.md").write_text("alpha", encoding="utf-8")
    (work / "sub" / "b.md").write_text("beta", encoding="utf-8")
    runtime.knowledge.index("work")
    runtime.knowledge.index("work", "sub")
    paths = {document.path for document in runtime.knowledge_store.list_documents()}
    assert paths == {"a.md", "sub/b.md"}


def test_meeting_rerun_reuses_the_note(runtime: Runtime) -> None:
    runtime.workflows._gateway = ScriptedGateway(meeting_router)
    for _ in range(2):
        run = runtime.workflow_store.create("meeting", {"transcript": TRANSCRIPT})
        runtime.workflows.execute(run.id)
    notes = runtime.services.notes.list()
    assert len(notes) == 1
    assert "[meeting:" in notes[0].body
    assert len(runtime.services.tasks.list()) == 2


def test_a_bad_action_is_skipped_not_fatal(runtime: Runtime) -> None:
    def router(system: str, human: str) -> str:
        if "action items" in system:
            return json.dumps(
                {
                    "actions": [
                        {"owner": "Ada", "action": "Good action", "due": ""},
                        {"owner": "Omar", "action": "Bad action", "due": "not-a-date"},
                    ]
                }
            )
        return meeting_router(system, human)

    runtime.workflows._gateway = ScriptedGateway(router)
    run = runtime.workflow_store.create("meeting", {"transcript": TRANSCRIPT})
    result = runtime.workflows.execute(run.id)
    stored = runtime.workflow_store.require(run.id)
    assert stored.status == "succeeded"
    assert stored.partial is True
    assert [task.title for task in runtime.services.tasks.list()] == ["Good action"]
    assert result["errors"]


def test_model_patch_coerces_text_booleans(app: Application) -> None:
    api_call(
        app,
        "POST",
        "/api/v1/models",
        body={"name": "primary", "provider": "openai", "model_id": "x"},
    )
    disabled = api_call(app, "PATCH", "/api/v1/models/primary", body={"enabled": "false"})
    assert disabled.status == 200
    assert as_json(disabled)["enabled"] is False
    enabled = api_call(app, "PATCH", "/api/v1/models/primary", body={"enabled": "true"})
    assert as_json(enabled)["enabled"] is True
    strength = api_call(app, "PATCH", "/api/v1/models/primary", body={"strength": "4"})
    assert as_json(strength)["strength"] == 4


def test_upload_target_must_be_a_file(runtime: Runtime, data_dir: Path) -> None:
    (data_dir / "work" / "sub").mkdir(parents=True, exist_ok=True)
    with pytest.raises(ValidationError):
        runtime.uploads.start("work", "", 5)
    with pytest.raises(ValidationError):
        runtime.uploads.start("work", "sub", 5)


def test_fts_drift_is_detected_and_repaired(runtime: Runtime, data_dir: Path) -> None:
    (data_dir / "work" / "a.md").write_text("alpha beta gamma", encoding="utf-8")
    runtime.knowledge.index("work")
    assert runtime.knowledge.status()["consistent"] is True

    row = (
        runtime.services.storage.db.connection()
        .execute("SELECT id, text FROM chunks LIMIT 1")
        .fetchone()
    )
    runtime.services.storage.db.connection().execute(
        "INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', ?, ?)",
        (row["id"], row["text"]),
    )
    assert runtime.knowledge.status()["consistent"] is False
    runtime.knowledge.repair()
    assert runtime.knowledge.status()["consistent"] is True


def test_dst_gap_occurrences_are_skipped(runtime: Runtime) -> None:
    series = runtime.services.calendar.create(
        title="Early call",
        starts_at="2026-03-27T01:30:00Z",
        ends_at="2026-03-27T02:00:00Z",
        recurrence={"freq": "daily", "timezone": "Europe/London"},
    )
    view = runtime.services.calendar.between(
        start="2026-03-26T00:00:00Z",
        end="2026-03-31T00:00:00Z",
        timezone="Europe/London",
    )
    dates = [item.local_start[:10] for item in view.occurrences]
    # 29 March 01:30 does not exist in London (clocks go 01:00 -> 02:00).
    assert dates == ["2026-03-27", "2026-03-28", "2026-03-30"]
    assert series.id


def test_duplicate_fallback_names_are_tried_once(runtime: Runtime) -> None:
    settings = replace(
        runtime.settings_provider(),
        default_model="primary",
        llm_retries=0,
        model_fallbacks=["backup", "backup", "primary"],
    )
    runtime.models.add("primary", "openai", "p", input_price=1.0, output_price=2.0)
    runtime.models.add("backup", "openai", "b", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    primary = FakeChatModel(error_kinds=["timeout"])
    backup = FakeChatModel(responses=["from backup"])
    from desktop_assistant.llm import Gateway

    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: primary if record.name == "primary" else backup,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    from langchain_core.messages import HumanMessage

    result = gateway.chat([HumanMessage(content="hi")])
    assert result.model == "backup"
    assert backup.calls == 1


def test_weak_and_list_etags(app: Application) -> None:
    task = as_json(api_call(app, "POST", "/api/v1/tasks", body={"title": "Tagged"}))
    patched = api_call(
        app,
        "PATCH",
        f"/api/v1/tasks/{task['id']}",
        body={"title": "Renamed"},
        headers={"if-match": 'W/"1"'},
    )
    assert patched.status == 200
    cached = api_call(
        app,
        "GET",
        f"/api/v1/tasks/{task['id']}",
        headers={"if-none-match": '"0", "2"'},
    )
    assert cached.status == 304


def test_percent_encoded_traversal_is_refused(app: Application) -> None:
    response = api_call(
        app,
        "GET",
        "/api/v1/files/content?workspace=work&path=%2e%2e%2fsecret.txt",
    )
    assert response.status == 403
    assert as_json(response)["error"]["code"] == "path_not_allowed"


def test_upload_cannot_complete_twice(runtime: Runtime) -> None:
    payload = b"hello"
    upload = runtime.uploads.start("work", "a.txt", len(payload))
    runtime.uploads.append(upload.id, 0, payload)
    runtime.uploads.complete(upload.id)
    with pytest.raises(ValidationError):
        runtime.uploads.complete(upload.id)


def test_purge_can_remove_workspace_files(runtime: Runtime, data_dir: Path) -> None:
    work = data_dir / "work"
    (work / "keep.txt").write_text("data", encoding="utf-8")
    (work / "presentations").mkdir(exist_ok=True)
    (work / "presentations" / "deck.html").write_text("<html>", encoding="utf-8")
    result = runtime.data.purge("DELETE EVERYTHING", include_workspace_files=True)
    assert result["verification"]["workspace_files_removed"] is True
    assert not (work / "keep.txt").exists()
    assert not (work / "presentations").exists()
