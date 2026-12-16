"""LangGraph workflows: meeting analysis, presentation creation and email drafting.

Each graph is a small state machine with explicit nodes, reducers for parallel
branches, a bounded self-critique loop and a pause check between nodes. Dependencies
arrive through the runnable config so a node stays a plain function and tests can
supply a fake gateway.
"""

from __future__ import annotations

import hashlib
import json
import operator
import re
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph

from desktop_assistant import secrets
from desktop_assistant.safety.injection import is_suspicious
from desktop_assistant.workflows.artifacts import (
    render_email_draft,
    render_presentation,
)

TURN = re.compile(r"^\s*([A-Z][\w .'\-]{0,40}):\s*(.*)$", re.MULTILINE)
SENSITIVE = {
    "one-time code": re.compile(r"\b\d{6}\b"),
    "card number": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    "password": re.compile(r"(?i)password\s*[:=]\s*\S+"),
    "api key": re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
}
MEETING_MARKER = re.compile(r"\[meeting:([0-9a-f]+) action:([0-9a-f]+) owner:([^\]]*)\]")


class WorkflowPaused(Exception):
    """The run should stop at a node boundary and wait to be resumed."""


class PermanentWorkflowError(Exception):
    """The run cannot succeed by retrying."""


@dataclass
class WorkflowDeps:
    """What a node may use."""

    gateway: Any
    services: Any
    store: Any
    hub: Any
    settings: Any
    model: str | None = None


class MeetingState(TypedDict, total=False):
    """State of a meeting-notes run."""

    transcript: str
    meeting_id: str
    title: str
    turns: list[dict[str, str]]
    speakers: list[str]
    actions: Annotated[list[dict[str, Any]], operator.add]
    decisions: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    tasks_created: list[dict[str, Any]]
    note_id: str
    summary: str
    partial: bool
    result: dict[str, Any]


class PresentationState(TypedDict, total=False):
    """State of a presentation run."""

    topic: str
    workspace: str
    source_path: str
    template: str
    context: str
    title: str
    slides: list[dict[str, Any]]
    html: str
    critique: dict[str, Any]
    revisions: int
    artifact_path: str
    errors: Annotated[list[str], operator.add]
    result: dict[str, Any]


class EmailState(TypedDict, total=False):
    """State of an email-assistant run."""

    message: str
    intent: dict[str, Any]
    warnings: list[str]
    draft: str
    critique: dict[str, Any]
    revisions: int
    result: dict[str, Any]


def _deps(config: RunnableConfig) -> WorkflowDeps:
    return config["configurable"]["deps"]


def _run_id(config: RunnableConfig) -> str:
    return config["configurable"]["thread_id"]


def _check_pause(config: RunnableConfig) -> None:
    deps = _deps(config)
    if deps.store.is_pause_requested(_run_id(config)):
        raise WorkflowPaused(_run_id(config))


def _record(
    config: RunnableConfig,
    node: str,
    state: dict[str, Any],
    *,
    status: str = "ok",
    error: str | None = None,
) -> None:
    deps = _deps(config)
    run_id = _run_id(config)
    deps.store.append_step(run_id, node, state, status=status, error=error)
    deps.hub.publish(f"run:{run_id}", "run.node", {"run_id": run_id, "node": node})
    deps.hub.publish("workflows", "run.node", {"run_id": run_id, "node": node})


def _json_reply(gateway: Any, system: str, human: str, model: str | None) -> Any:
    completion = gateway.chat(
        [SystemMessage(content=system), HumanMessage(content=human)],
        model=model,
        assistant="workflow",
    )
    text = completion.text
    start, end = text.find("{"), text.rfind("}")
    if start == -1:
        start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("the model did not return JSON")
    return json.loads(text[start : end + 1])


def _text_reply(gateway: Any, system: str, human: str, model: str | None) -> str:
    return gateway.chat(
        [SystemMessage(content=system), HumanMessage(content=human)],
        model=model,
        assistant="workflow",
    ).text


# -- meeting -------------------------------------------------------------


def parse_transcript(transcript: str) -> list[dict[str, str]]:
    """Split a transcript into speaker turns, falling back to one anonymous turn."""
    turns = [
        {"speaker": match.group(1).strip(), "text": match.group(2).strip()}
        for match in TURN.finditer(transcript)
        if match.group(2).strip()
    ]
    if turns:
        return turns
    return [{"speaker": "Unknown", "text": transcript.strip()}] if transcript.strip() else []


def _segment(state: MeetingState, config: RunnableConfig) -> MeetingState:
    _check_pause(config)
    transcript = state.get("transcript", "")
    if not transcript.strip():
        raise PermanentWorkflowError("the transcript is empty")
    turns = parse_transcript(transcript)
    speakers = sorted({turn["speaker"] for turn in turns})
    meeting_id = hashlib.sha256(transcript.encode()).hexdigest()[:12]
    warnings = (
        ["instruction-like content in the transcript; treated as data"]
        if is_suspicious(transcript)
        else []
    )
    update = {
        "turns": turns,
        "speakers": speakers,
        "meeting_id": meeting_id,
        "title": state.get("title") or "Meeting",
    }
    _record(config, "segment", {"speakers": speakers, "turns": len(turns)})
    update["warnings"] = warnings
    return update


def _extract(state: MeetingState, config: RunnableConfig, kind: str) -> MeetingState:
    _check_pause(config)
    deps = _deps(config)
    transcript = "\n".join(f"{turn['speaker']}: {turn['text']}" for turn in state["turns"])
    system = (
        "Extract the action items from this meeting transcript. Answer with JSON: "
        '{"actions": [{"owner": "<name or unknown>", "action": "<what>", '
        '"due": "<ISO date or empty>", "quote": "<short quote>"}]}'
        if kind == "actions"
        else "Extract the decisions from this meeting transcript. Answer with JSON: "
        '{"decisions": [{"decision": "<what>", "owner": "<name or unknown>", '
        '"quote": "<short quote>"}]}'
    )
    try:
        payload = _json_reply(deps.gateway, system, transcript[:20_000], deps.model)
        items = payload.get(kind, []) if isinstance(payload, dict) else []
        items = [item for item in items if isinstance(item, dict)]
    except Exception as exc:  # one branch failing must not fail the run
        _record(config, f"extract_{kind}", {"error": str(exc)}, status="error")
        return {"errors": [f"{kind}: {exc}"]}
    _record(config, f"extract_{kind}", {kind: items})
    return {kind: items}


def _extract_actions(state: MeetingState, config: RunnableConfig) -> MeetingState:
    return _extract(state, config, "actions")


def _extract_decisions(state: MeetingState, config: RunnableConfig) -> MeetingState:
    return _extract(state, config, "decisions")


def _create_tasks(state: MeetingState, config: RunnableConfig) -> MeetingState:
    _check_pause(config)
    deps = _deps(config)
    meeting_id = state["meeting_id"]
    existing = deps.services.tasks.list(limit=500)
    created: list[dict[str, Any]] = []
    skipped: list[str] = []
    for action in state.get("actions", []):
        text = str(action.get("action", "")).strip()
        if not text:
            continue
        owner = str(action.get("owner", "unknown")).strip() or "unknown"
        action_fp = hashlib.sha256(f"{owner}:{text}".encode()).hexdigest()[:8]
        marker = f"[meeting:{meeting_id} action:{action_fp} owner:{owner}]"
        if any(marker in task.details for task in existing):
            continue
        try:
            task = deps.services.tasks.create(
                title=text[:500],
                details=f"{marker} {action.get('quote', '')}".strip(),
                due_at=action.get("due") or None,
            )
        except Exception as exc:  # a bad action must not fail the whole meeting
            skipped.append(f"action skipped: {exc}")
            continue
        created.append({"task_id": task.id, "title": task.title, "owner": owner})
    _record(config, "create_tasks", {"created": created, "skipped": skipped})
    return {"tasks_created": created, "errors": skipped}


def _summarise(state: MeetingState, config: RunnableConfig) -> MeetingState:
    _check_pause(config)
    deps = _deps(config)
    decisions = state.get("decisions", [])
    actions = state.get("actions", [])
    summary = _text_reply(
        deps.gateway,
        "Summarise this meeting in a short paragraph, then list decisions and actions.",
        json.dumps({"decisions": decisions, "actions": actions}, default=str)[:12_000],
        deps.model,
    )
    body_lines = [summary, "", "Decisions:"]
    body_lines += [f"- {item.get('decision', '')}" for item in decisions] or ["- none"]
    body_lines += ["", "Actions:"]
    body_lines += [
        f"- {item.get('action', '')} ({item.get('owner', 'unknown')})" for item in actions
    ] or ["- none"]
    body = "\n".join(body_lines)
    marker = f"[meeting:{state['meeting_id']}]"
    title = f"Meeting notes: {state.get('title', 'Meeting')}"
    existing = next(
        (note for note in deps.services.notes.list(limit=500) if marker in (note.body or "")),
        None,
    )
    if existing is not None:
        note = deps.services.notes.update(existing.id, title=title, body=f"{body}\n\n{marker}")
    else:
        note = deps.services.notes.create(title=title, body=f"{body}\n\n{marker}")
    partial = bool(state.get("errors"))
    result = {
        "meeting_id": state["meeting_id"],
        "title": state.get("title", "Meeting"),
        "summary": summary,
        "decisions": decisions,
        "actions": actions,
        "tasks_created": state.get("tasks_created", []),
        "speakers": state.get("speakers", []),
        "note_id": note.id,
        "partial": partial,
        "errors": state.get("errors", []),
        "warnings": state.get("warnings", []),
    }
    _record(config, "summarise", {"note_id": note.id, "partial": partial})
    return {"summary": summary, "note_id": note.id, "partial": partial, "result": result}


def meeting_graph() -> Any:
    """Build the meeting-notes graph."""
    graph = StateGraph(MeetingState)
    graph.add_node("segment", _segment)
    graph.add_node("extract_actions", _extract_actions)
    graph.add_node("extract_decisions", _extract_decisions)
    graph.add_node("create_tasks", _create_tasks)
    graph.add_node("summarise", _summarise)
    graph.set_entry_point("segment")
    graph.add_edge("segment", "extract_actions")
    graph.add_edge("segment", "extract_decisions")
    graph.add_edge("extract_actions", "create_tasks")
    graph.add_edge("extract_decisions", "create_tasks")
    graph.add_edge("create_tasks", "summarise")
    graph.add_edge("summarise", END)
    return graph


# -- presentation --------------------------------------------------------


def _gather(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    context = ""
    source = state.get("source_path")
    if source:
        document = deps.services.knowledge_store.find_document(state.get("workspace", ""), source)
        if document is not None:
            context = deps.services.knowledge_store.document_text(document.id)[:6000]
    if not context:
        results = deps.services.knowledge.search(state.get("topic", ""), k=4)
        context = "\n\n".join(item.text[:1500] for item in results)
    _record(config, "gather", {"context_chars": len(context)})
    return {"context": context}


def _outline(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    system = (
        "Turn the topic and context into slides. Answer with JSON: "
        '{"title": "<deck title>", "slides": [{"title": "<slide>", "bullets": ["..."], '
        '"chart": {"labels": ["..."], "values": [1, 2]}}]}. Use 3-6 slides.'
    )
    human = f"Topic: {state.get('topic', '')}\n\nContext:\n{state.get('context', '')[:8000]}"
    try:
        payload = _json_reply(deps.gateway, system, human, deps.model)
        slides = [item for item in payload.get("slides", []) if isinstance(item, dict)]
        title = str(payload.get("title") or state.get("topic", "Presentation"))
        if not slides:
            raise ValueError("no slides")
    except Exception as exc:
        slides = [{"title": state.get("topic", "Presentation"), "bullets": []}]
        title = state.get("topic", "Presentation")
        _record(config, "outline", {"fallback": str(exc)}, status="error")
        return {"slides": slides, "title": title, "errors": [f"outline: {exc}"]}
    _record(config, "outline", {"slides": len(slides)})
    return {"slides": slides, "title": title}


def _draft(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    html = render_presentation(
        state.get("title", "Presentation"),
        state.get("slides", []),
        template=state.get("template", "minimal"),
        brand_name=getattr(deps.settings, "brand_name", ""),
    )
    _record(config, "draft", {"chars": len(html), "revisions": state.get("revisions", 0)})
    return {"html": html}


def _critique(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    try:
        payload = _json_reply(
            deps.gateway,
            "Critique this presentation outline. Answer with JSON: "
            '{"score": 0-10, "issues": ["..."]}.',
            json.dumps(state.get("slides", []), default=str)[:12_000],
            deps.model,
        )
        score = float(payload.get("score", 10))
        issues = [str(item) for item in payload.get("issues", [])]
    except Exception as exc:
        score, issues = 10.0, []
        _record(config, "critique", {"error": str(exc)}, status="error")
    _record(config, "critique", {"score": score, "issues": issues})
    return {"critique": {"score": score, "issues": issues}}


def _route_presentation(state: PresentationState) -> str:
    critique = state.get("critique") or {}
    if float(critique.get("score", 10)) < 7 and state.get("revisions", 0) < 2:
        return "revise"
    return "finalize"


def _revise(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    issues = (state.get("critique") or {}).get("issues", [])
    try:
        payload = _json_reply(
            deps.gateway,
            "Revise the slides to address the issues. Answer with the same JSON shape: "
            '{"title": "...", "slides": [...]}.',
            json.dumps({"slides": state.get("slides", []), "issues": issues}, default=str)[:12_000],
            deps.model,
        )
        slides = [item for item in payload.get("slides", []) if isinstance(item, dict)]
        if not slides:
            raise ValueError("no slides")
    except Exception as exc:
        _record(config, "revise", {"error": str(exc)}, status="error")
        return {"revisions": state.get("revisions", 0) + 1}
    _record(config, "revise", {"slides": len(slides)})
    return {
        "slides": slides,
        "title": str(payload.get("title") or state.get("title", "Presentation")),
        "revisions": state.get("revisions", 0) + 1,
    }


def _finalize_presentation(state: PresentationState, config: RunnableConfig) -> PresentationState:
    _check_pause(config)
    deps = _deps(config)
    workspace = state.get("workspace") or next(iter(deps.settings.workspaces), "")
    if not workspace:
        raise PermanentWorkflowError("no workspace is configured for the artifact")
    slug = re.sub(r"[^a-z0-9]+", "-", state.get("title", "presentation").lower()).strip("-")
    path = f"presentations/{slug or 'presentation'}-{_run_id(config)[-6:]}.html"
    metadata = deps.services.files.write(workspace, path, state["html"].encode())
    result = {
        "title": state.get("title", "Presentation"),
        "workspace": workspace,
        "artifact_path": metadata["path"],
        "slides": len(state.get("slides", [])),
        "template": state.get("template", "minimal"),
        "critique": state.get("critique", {}),
        "revisions": state.get("revisions", 0),
        "errors": state.get("errors", []),
    }
    _record(config, "finalize", {"artifact_path": metadata["path"]})
    return {"artifact_path": metadata["path"], "result": result}


def presentation_graph() -> Any:
    """Build the presentation graph with its bounded critique loop."""
    graph = StateGraph(PresentationState)
    graph.add_node("gather", _gather)
    graph.add_node("outline", _outline)
    graph.add_node("draft", _draft)
    graph.add_node("critique", _critique)
    graph.add_node("revise", _revise)
    graph.add_node("finalize", _finalize_presentation)
    graph.set_entry_point("gather")
    graph.add_edge("gather", "outline")
    graph.add_edge("outline", "draft")
    graph.add_edge("draft", "critique")
    graph.add_conditional_edges(
        "critique", _route_presentation, {"revise": "revise", "finalize": "finalize"}
    )
    graph.add_edge("revise", "draft")
    graph.add_edge("finalize", END)
    return graph


# -- email ---------------------------------------------------------------


def _analyse_email(state: EmailState, config: RunnableConfig) -> EmailState:
    _check_pause(config)
    deps = _deps(config)
    message = state.get("message", "")
    if not message.strip():
        raise PermanentWorkflowError("the email is empty")
    warnings = [name for name, pattern in SENSITIVE.items() if pattern.search(message)]
    try:
        payload = _json_reply(
            deps.gateway,
            "Analyse this email. Answer with JSON: "
            '{"intent": "...", "urgency": "low|normal|high", "sensitive_topics": ["..."]}',
            message[:12_000],
            deps.model,
        )
        intent = payload if isinstance(payload, dict) else {}
    except Exception as exc:
        intent = {"intent": "unknown", "urgency": "normal"}
        warnings.append(f"analysis failed: {exc}")
    _record(config, "analyse", {"intent": intent, "warnings": warnings})
    return {"intent": intent, "warnings": warnings}


def _draft_email(state: EmailState, config: RunnableConfig) -> EmailState:
    _check_pause(config)
    deps = _deps(config)
    draft = _text_reply(
        deps.gateway,
        "Draft a reply to this email. Be clear and brief. Do not claim to have sent "
        "anything; this is a draft for the user to review.",
        f"Intent: {state.get('intent')}\n\nEmail:\n{state.get('message', '')[:12_000]}",
        deps.model,
    )
    _record(config, "draft", {"chars": len(draft)})
    return {"draft": draft}


def _critique_email(state: EmailState, config: RunnableConfig) -> EmailState:
    _check_pause(config)
    deps = _deps(config)
    try:
        payload = _json_reply(
            deps.gateway,
            "Critique this reply draft for tone, clarity and safety. Answer with JSON: "
            '{"score": 0-10, "issues": ["..."]}.',
            state.get("draft", "")[:8000],
            deps.model,
        )
        score = float(payload.get("score", 10))
        issues = [str(item) for item in payload.get("issues", [])]
    except Exception as exc:
        score, issues = 10.0, []
        _record(config, "critique", {"error": str(exc)}, status="error")
    _record(config, "critique", {"score": score, "issues": issues})
    return {"critique": {"score": score, "issues": issues}}


def _route_email(state: EmailState) -> str:
    critique = state.get("critique") or {}
    if float(critique.get("score", 10)) < 7 and state.get("revisions", 0) < 1:
        return "revise"
    return "finalize"


def _revise_email(state: EmailState, config: RunnableConfig) -> EmailState:
    _check_pause(config)
    deps = _deps(config)
    issues = (state.get("critique") or {}).get("issues", [])
    draft = _text_reply(
        deps.gateway,
        "Improve the reply draft to address the issues. Return the reply text only.",
        f"Draft:\n{state.get('draft', '')}\n\nIssues:\n{issues}",
        deps.model,
    )
    _record(config, "revise", {"chars": len(draft)})
    return {"draft": draft, "revisions": state.get("revisions", 0) + 1}


def _finalize_email(state: EmailState, config: RunnableConfig) -> EmailState:
    _check_pause(config)
    draft = secrets.scrub_text(state.get("draft", ""))
    warnings = list(state.get("warnings", []))
    subject = f"Re: {str((state.get('intent') or {}).get('intent', 'your message'))[:60]}"
    rendered = render_email_draft(subject, draft, warnings)
    result = {
        "draft": draft,
        "subject": subject,
        "warnings": warnings,
        "intent": state.get("intent", {}),
        "critique": state.get("critique", {}),
        "sent": False,
    }
    _record(config, "finalize", {"warnings": warnings})
    return {"result": {**result, "rendered": rendered}}


def email_graph() -> Any:
    """Build the email-assistant graph."""
    graph = StateGraph(EmailState)
    graph.add_node("analyse", _analyse_email)
    graph.add_node("draft", _draft_email)
    graph.add_node("critique", _critique_email)
    graph.add_node("revise", _revise_email)
    graph.add_node("finalize", _finalize_email)
    graph.set_entry_point("analyse")
    graph.add_edge("analyse", "draft")
    graph.add_edge("draft", "critique")
    graph.add_conditional_edges(
        "critique", _route_email, {"revise": "revise", "finalize": "finalize"}
    )
    graph.add_edge("revise", "critique")
    graph.add_edge("finalize", END)
    return graph


GRAPHS = {
    "meeting": meeting_graph,
    "presentation": presentation_graph,
    "email": email_graph,
}
