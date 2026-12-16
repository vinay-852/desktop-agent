"""Knowledge: loaders, incremental indexing, retrieval, answers, contradictions, eval."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from desktop_assistant.knowledge.chunking import split
from desktop_assistant.knowledge.loaders import SkipFile, load
from desktop_assistant.llm import Gateway
from desktop_assistant.runtime import Runtime
from support.fakes import FakeChatModel


def work_dir(data_dir: Path) -> Path:
    directory = data_dir / "work"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def write(data_dir: Path, name: str, text: str) -> Path:
    path = work_dir(data_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def fake_gateway(runtime: Runtime, responses: list[str]) -> FakeChatModel:
    settings = replace(
        runtime.settings_provider(),
        default_model="primary",
        llm_retries=0,
        model_fallbacks=[],
    )
    if runtime.models.get("primary") is None:
        runtime.models.add("primary", "openai", "fake", input_price=1.0, output_price=2.0)
    runtime.models.set_default("primary")
    fake = FakeChatModel(responses=responses, usage_in=100, usage_out=20)
    gateway = Gateway(
        runtime.models,
        runtime.call_log,
        lambda: settings,
        model_factory=lambda record: fake,
        sleep=lambda _seconds: None,
        require_keys=False,
    )
    runtime.knowledge._gateway = gateway
    return fake


def test_text_loader_takes_the_title_from_a_heading(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    loaded = load(path, b"# Van booking\n\nCall the depot on Monday.")
    assert loaded.title == "Van booking"
    assert "depot" in loaded.text
    assert loaded.kind == "text"


def test_csv_loader_builds_a_table_with_a_header(tmp_path: Path) -> None:
    loaded = load(tmp_path / "people.csv", b"name,project\nAda,Apollo\nGrace,Mercury\n")
    assert loaded.kind == "table"
    assert "name | project" in loaded.text
    assert "Ada | Apollo" in loaded.text


def test_html_loader_strips_tags(tmp_path: Path) -> None:
    loaded = load(tmp_path / "page.html", b"<html><body><h1>Report</h1><p>Hello</p></body></html>")
    assert "Report" in loaded.text and "Hello" in loaded.text
    assert "<p>" not in loaded.text


def test_pdf_is_skipped_with_a_reason(tmp_path: Path) -> None:
    with pytest.raises(SkipFile, match="PDF"):
        load(tmp_path / "scan.pdf", b"%PDF-1.4 ...")


def test_binary_is_skipped(tmp_path: Path) -> None:
    with pytest.raises(SkipFile, match="binary"):
        load(tmp_path / "data.txt", b"\x00\x01\x02")


def test_chunking_keeps_everything_and_respects_the_size() -> None:
    text = "\n\n".join(f"Paragraph {index} " + ("word " * 40) for index in range(20))
    chunks = split(text, size=400, overlap=80)
    assert len(chunks) > 1
    assert all(len(chunk.text) <= 400 for chunk in chunks)
    assert chunks[0].start == 0
    assert [chunk.start for chunk in chunks] == sorted(chunk.start for chunk in chunks)
    assert chunks[-1].end <= len(text)


def test_chunking_overlaps_when_a_block_is_split_further() -> None:
    chunks = split("word " * 300, size=400, overlap=80)
    assert len(chunks) > 1
    assert chunks[1].start < chunks[0].end


def test_indexing_records_documents_and_skips(
    tmp_path: Path, runtime: Runtime, data_dir: Path
) -> None:
    write(data_dir, "notes.md", "# Van\n\nBook the van for Saturday.")
    write(data_dir, "people.csv", "name,project\nAda,Apollo\n")
    (work_dir(data_dir) / "scan.pdf").write_bytes(b"%PDF-1.4")
    summary = runtime.knowledge.index("work")
    assert summary["indexed"] == 2
    assert summary["skipped"] == 1
    status = runtime.knowledge.status()
    assert status["documents"] == 3
    assert status["chunks"] > 0
    assert status["consistent"] is True
    skipped = [doc for doc in status["documents_detail"] if doc["status"] == "skipped"]
    assert "PDF" in (skipped[0]["error"] or "")


def test_indexing_is_incremental(tmp_path: Path, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "a.md", "alpha content")
    write(data_dir, "b.md", "beta content")
    first = runtime.knowledge.index("work")
    assert first["indexed"] == 2
    second = runtime.knowledge.index("work")
    assert second["indexed"] == 0 and second["unchanged"] == 2
    write(data_dir, "a.md", "alpha content changed")
    third = runtime.knowledge.index("work")
    assert third["indexed"] == 1 and third["unchanged"] == 1
    (work_dir(data_dir) / "b.md").unlink()
    fourth = runtime.knowledge.index("work")
    assert fourth["removed"] == 1


def test_indexing_resumes_after_a_partial_run(
    tmp_path: Path, runtime: Runtime, data_dir: Path
) -> None:
    write(data_dir, "a.md", "alpha")
    write(data_dir, "b.md", "beta")
    partial = runtime.knowledge.index("work", "a.md")
    assert partial["indexed"] == 1
    resumed = runtime.knowledge.index("work")
    assert resumed["indexed"] == 1 and resumed["unchanged"] == 1


def test_rebuild_drops_and_recreates(tmp_path: Path, runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "a.md", "alpha")
    runtime.knowledge.index("work")
    rebuilt = runtime.knowledge.rebuild("work")
    assert rebuilt["indexed"] == 1
    assert rebuilt["documents_removed"] == 1
    assert runtime.knowledge.status()["documents"] == 1


def test_retrieval_respects_the_workspace_boundary(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "work.md", "the van is booked for saturday")
    secret = data_dir / "secret"
    secret.mkdir()
    (secret / "private.md").write_text("the van secret is hidden", encoding="utf-8")
    settings = replace(
        runtime.settings_provider(),
        workspaces={
            **runtime.settings_provider().workspaces,
            "secret": str(secret),
        },
    )
    runtime.services.files._workspaces = dict(settings.workspaces)
    runtime.knowledge._settings = lambda: settings
    runtime.knowledge.index("work")
    runtime.knowledge.index("secret")
    restricted = runtime.knowledge.search("van", workspace="work")
    assert restricted and all(item.workspace == "work" for item in restricted)
    both = runtime.knowledge.search("van", allowed=["work", "secret"])
    assert {item.workspace for item in both} == {"work", "secret"}


def test_hybrid_retrieval_explains_its_ranking(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "Book the van with the depot for Saturday morning.")
    write(data_dir, "tax.md", "The annual tax report is due in April.")
    runtime.knowledge.index("work")
    results = runtime.knowledge.search("van depot")
    assert results
    assert results[0].path == "van.md"
    why = results[0].why
    assert why["keyword_rank"] is not None
    assert why["semantic_rank"] is not None
    assert why["rrf"] > 0


def test_answer_carries_sources(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    runtime.knowledge.index("work")
    fake_gateway(runtime, ["The van is booked for Saturday [1]."])
    answer = runtime.knowledge.ask("when is the van booked?")
    assert answer.found is True
    assert "[1]" in answer.text
    assert answer.sources and answer.sources[0]["path"] == "van.md"
    assert answer.completion is not None and answer.completion.tokens_in == 100


def test_missing_answer_does_not_call_the_model(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    runtime.knowledge.index("work")
    fake = fake_gateway(runtime, ["should not be used"])
    answer = runtime.knowledge.ask("what is the capital of Peru?")
    assert answer.found is False
    assert "could not find" in answer.text
    assert answer.sources == []
    assert fake.calls == 0


def test_contradictions_are_surfaced_and_stored(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "one.md", "The project deadline is 12 May 2026.")
    write(data_dir, "two.md", "The project deadline is 30 June 2026.")
    runtime.knowledge.index("work")
    fake_gateway(
        runtime,
        [
            "The two documents disagree about the deadline [1][2].",
            json.dumps(
                {
                    "contradicts": True,
                    "explanation": "the deadline is 12 May in one file and 30 June in the other",
                }
            ),
        ],
    )
    answer = runtime.knowledge.ask("when is the project deadline?", check_conflicts=True)
    assert answer.conflicts
    stored = runtime.knowledge.contradictions()
    assert stored and stored[0]["status"] == "open"
    assert runtime.knowledge.dismiss_contradiction(stored[0]["id"]) is True
    assert runtime.knowledge.contradictions() == []


def test_table_question_uses_the_csv(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "projects.csv", "person,project\nAda,Apollo\nGrace,Mercury\n")
    runtime.knowledge.index("work")
    fake_gateway(runtime, ["Ada worked on Apollo."])
    answer = runtime.knowledge.table_answer("who worked on Apollo?")
    assert answer.found is True
    assert answer.sources[0]["path"] == "projects.csv"
    assert answer.sources[0]["why"] == {"table": True}


def test_evaluation_tracks_recall_and_mrr(runtime: Runtime, data_dir: Path) -> None:
    write(data_dir, "van.md", "The van is booked for Saturday.")
    write(data_dir, "tax.md", "The tax report is due in April.")
    runtime.knowledge.index("work")
    runtime.knowledge.add_eval_question("when is the van booked", ["van.md"])
    runtime.knowledge.add_eval_question("when is the tax report due", ["tax.md"])
    result = runtime.knowledge.eval_run(k=2)
    assert result["recall"] == 1.0
    assert result["mrr"] == 1.0
    runs = runtime.knowledge.eval_runs()
    assert runs[0]["recall"] == 1.0
