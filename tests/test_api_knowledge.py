"""Knowledge endpoints: index, documents, search, ask, contradictions, evaluation."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

from desktop_assistant.api.app import Application
from desktop_assistant.llm import Gateway
from desktop_assistant.runtime import Runtime
from support.api import api_call, as_json
from support.fakes import FakeChatModel


def write(data_dir: Path, name: str, text: str) -> None:
    directory = data_dir / "work"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text, encoding="utf-8")


def fake_gateway(runtime: Runtime, responses: list[str]) -> FakeChatModel:
    settings = replace(
        runtime.settings_provider(), default_model="primary", llm_retries=0, model_fallbacks=[]
    )
    if runtime.models.get("primary") is None:
        runtime.models.add("primary", "openai", "fake", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    fake = FakeChatModel(responses=responses, usage_in=100, usage_out=20)
    runtime.knowledge._gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: fake,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    return fake


def wait_for(predicate, timeout: float = 8.0) -> object:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition was not met in time")


def test_index_scan_runs_as_a_job(app: Application, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "notes.md", "# Van\n\nBook the van for Saturday.")
    runtime.runner.start()
    try:
        started = api_call(app, "POST", "/api/v1/index/scan", body={"workspace": "work"})
        assert started.status == 202
        job_id = as_json(started)["job_id"]
        wait_for(lambda: runtime.queue.require(job_id).status == "succeeded")
        status = as_json(api_call(app, "GET", "/api/v1/index"))
        assert status["documents"] == 1
        assert status["chunks"] >= 1
        assert status["consistent"] is True
        documents = as_json(api_call(app, "GET", "/api/v1/documents"))
        assert documents["items"][0]["path"] == "notes.md"
    finally:
        runtime.runner.stop()


def test_scan_rejects_an_unknown_workspace(app: Application) -> None:
    response = api_call(app, "POST", "/api/v1/index/scan", body={"workspace": "nope"})
    assert response.status == 400


def test_search_and_ask_with_sources(app: Application, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday morning.")
    runtime.knowledge.index("work")
    fake_gateway(runtime, ["The van is booked for Saturday [1]."])

    search = as_json(
        api_call(app, "POST", "/api/v1/knowledge/search", body={"question": "van booked"})
    )
    assert search["items"][0]["path"] == "van.md"
    assert search["items"][0]["why"]["keyword_rank"] is not None

    answer = as_json(
        api_call(app, "POST", "/api/v1/knowledge/ask", body={"question": "when is the van booked?"})
    )
    assert answer["found"] is True
    assert answer["sources"][0]["path"] == "van.md"
    assert answer["usage"]["tokens_in"] == 100


def test_not_found_is_a_normal_answer(app: Application, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    runtime.knowledge.index("work")
    fake_gateway(runtime, ["should not be used"])
    answer = as_json(
        api_call(app, "POST", "/api/v1/knowledge/ask", body={"question": "capital of Peru"})
    )
    assert answer["found"] is False
    assert "could not find" in answer["reply"]


def test_contradictions_can_be_listed_and_dismissed(
    app: Application, runtime: Runtime, data_dir: Path
) -> None:
    write(data_dir, "one.md", "The deadline is 12 May 2026.")
    write(data_dir, "two.md", "The deadline is 30 June 2026.")
    runtime.knowledge.index("work")
    fake_gateway(
        runtime,
        [
            "The documents disagree [1][2].",
            json.dumps({"contradicts": True, "explanation": "different deadlines"}),
        ],
    )
    answer = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/knowledge/ask",
            body={"question": "when is the deadline?", "conflicts": True},
        )
    )
    assert answer["conflicts"]
    listed = as_json(api_call(app, "GET", "/api/v1/contradictions"))
    assert listed["count"] == 1
    dismissed = api_call(app, "POST", f"/api/v1/contradictions/{listed['items'][0]['id']}/dismiss")
    assert dismissed.status == 204
    assert as_json(api_call(app, "GET", "/api/v1/contradictions"))["count"] == 0


def test_evaluation_endpoints(app: Application, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    runtime.knowledge.index("work")
    added = api_call(
        app,
        "POST",
        "/api/v1/eval/questions",
        body={"question": "when is the van booked", "expected_paths": ["van.md"]},
    )
    assert added.status == 201
    run = as_json(api_call(app, "POST", "/api/v1/eval/run", body={"k": 2}))
    assert run["recall"] == 1.0
    runs = as_json(api_call(app, "GET", "/api/v1/eval/runs"))
    assert runs["items"][0]["mrr"] == 1.0


def test_documents_assistant_returns_sources(
    app: Application, runtime: Runtime, data_dir: Path
) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    runtime.knowledge.index("work")
    fake_gateway(runtime, ["Saturday [1]."])
    reply = as_json(
        api_call(
            app,
            "POST",
            "/api/v1/assistants/documents/messages",
            body={"message": "when is the van booked?"},
        )
    )
    assert reply["reply"] == "Saturday [1]."
    assert reply["sources"][0]["path"] == "van.md"
    assert reply["tools_used"] == []
