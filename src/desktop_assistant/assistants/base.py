"""Assistants as LangGraph state machines.

Each turn is a small graph: think (ask the model), act (run one tool through the
services) and, when the step budget runs out, respond. Conversation history and memory
come from the M2/M5 services, so a restart loses nothing.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from desktop_assistant.assistants import tools as tool_registry
from desktop_assistant.config import Settings
from desktop_assistant.llm.gateway import Completion, Gateway
from desktop_assistant.safety.injection import is_suspicious, wrap_untrusted
from desktop_assistant.safety.policy import Decision
from desktop_assistant.services import Services


class AgentState(TypedDict, total=False):
    """What moves between the graph's nodes."""

    messages: list[BaseMessage]
    steps: int
    action: dict[str, Any] | None
    reply: str | None
    tools_used: list[str]
    completion: Completion | None
    model: str | None
    conversation_id: str | None
    dry_run: bool
    tainted: bool
    dry_run_previews: list[dict[str, Any]]


@dataclass(frozen=True)
class AssistantReply:
    """The answer and what it cost."""

    reply: str
    conversation_id: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    attempts: list[dict[str, Any]] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    dry_run: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


JSON_CONTRACT = (
    "Answer with JSON only, no prose and no code fences. Either "
    '{"reply": "<your answer>"} when you can answer, or '
    '{"action": "<tool name>", "args": {...}} when you need a tool. '
    "After a tool result, decide again; do not invent tool results. "
    # Some models answer with a native function call instead, which the provider
    # rejects when tool calling is not enabled on the request.
    "Do not emit a function call or tool-call object. The tools are described "
    "above only so you can name one in the action field; there is no function-"
    "calling interface. Your entire answer must be one JSON object."
)


def parse_decision(text: str) -> dict[str, Any] | None:
    """Extract the JSON object from a model answer, tolerating fences and prose."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def to_langchain(role: str, content: str) -> BaseMessage:
    """Convert a stored message to the LangChain message type for its role."""
    if role == "assistant":
        return AIMessage(content=content)
    if role == "system":
        return SystemMessage(content=content)
    return HumanMessage(content=content)


class Assistant:
    """Base class holding the graph, prompts and conversation plumbing."""

    name = "chat"
    description = "A general assistant."
    tool_names: tuple[str, ...] = ()
    instructions = "You are a helpful local desktop assistant. Be concise."

    def __init__(
        self,
        gateway: Gateway,
        services: Services,
        settings_provider: Callable[[], Settings] | None = None,
    ) -> None:
        """Bind the assistant to the gateway and services and compile its graph."""
        self._gateway = gateway
        self._services = services
        self._settings = settings_provider or (
            lambda: Settings(data_dir=services.storage.db.path.parent)
        )
        self._graph = self._build_graph()

    def reply(
        self,
        message: str,
        *,
        conversation_id: str | None = None,
        model: str | None = None,
        dry_run: bool = False,
    ) -> AssistantReply:
        """Answer one message, persisting the conversation and remembering context."""
        conversation = (
            self._services.conversations.get(conversation_id)
            if conversation_id
            else self._services.conversations.create(title=message[:60])
        )
        history = [
            to_langchain(stored.role, stored.content)
            for stored in self._services.conversations.messages(conversation.id, limit=30)
        ]
        self._services.conversations.add_message(conversation.id, role="user", content=message)
        answer, completion, tools_used, extra = self._answer(
            message, history, conversation.id, model, dry_run=dry_run
        )
        self._services.conversations.add_message(conversation.id, role="assistant", content=answer)
        return AssistantReply(
            reply=answer,
            conversation_id=conversation.id,
            model=completion.model if completion else "",
            tokens_in=completion.tokens_in if completion else 0,
            tokens_out=completion.tokens_out if completion else 0,
            cost_usd=completion.cost_usd if completion else 0.0,
            attempts=[attempt.to_dict() for attempt in completion.attempts] if completion else [],
            tools_used=tools_used,
            sources=list(extra.get("sources") or []),
            conflicts=list(extra.get("conflicts") or []),
            dry_run=list(extra.get("dry_run") or []),
            warnings=list(extra.get("warnings") or []),
        )

    def _answer(
        self,
        message: str,
        history: list[BaseMessage],
        conversation_id: str,
        model: str | None,
        *,
        dry_run: bool = False,
    ) -> tuple[str, Completion | None, list[str], dict[str, Any]]:
        """Produce one answer; subclasses can replace the graph with another strategy."""
        state: AgentState = {
            "messages": [*history, HumanMessage(content=message)],
            "steps": 0,
            "action": None,
            "reply": None,
            "tools_used": [],
            "model": model,
            "conversation_id": conversation_id,
            "dry_run": dry_run,
            "tainted": False,
            "dry_run_previews": [],
        }
        final = self._graph.invoke(state)
        completion: Completion | None = final.get("completion")
        answer = final.get("reply") or (completion.text if completion else "")
        return (
            answer,
            completion,
            list(final.get("tools_used") or []),
            {"dry_run": final.get("dry_run_previews") or []},
        )

    def system_prompt(self) -> str:
        """Build the system prompt, including tools and recent memories."""
        parts = [self.instructions]
        catalogue = tool_registry.catalogue(self.tool_names)
        if catalogue:
            parts.append(
                "Actions you may name in the action field (this is a menu, not a "
                "function-calling interface):\n" + json.dumps(catalogue, sort_keys=True)
            )
            parts.append(JSON_CONTRACT)
        else:
            parts.append("Answer plainly; you have no tools.")
        memories = self._services.memories.recall(limit=10)
        if memories:
            remembered = "\n".join(f"- {memory.content}" for memory in memories)
            parts.append("Things the user asked you to remember:\n" + remembered)
        return "\n\n".join(parts)

    def _build_graph(self) -> Any:
        graph = StateGraph(AgentState)
        graph.add_node("think", self._think)
        graph.add_node("act", self._act)
        graph.add_node("respond", self._respond)
        graph.set_entry_point("think")
        graph.add_conditional_edges(
            "think",
            self._route,
            {"act": "act", "respond": "respond", "done": END},
        )
        graph.add_conditional_edges("act", self._route_after_act, {"think": "think", "done": END})
        graph.add_edge("respond", END)
        return graph.compile()

    @staticmethod
    def _route_after_act(state: AgentState) -> str:
        """Stop when the action was denied, previewed or sent for approval."""
        return "done" if state.get("reply") else "think"

    def _route(self, state: AgentState) -> str:
        if state.get("action"):
            return "act"
        if state.get("reply") is not None:
            return "done"
        if state.get("steps", 0) >= self._settings().llm_max_steps:
            return "respond"
        return "done"

    def _think(self, state: AgentState) -> AgentState:
        completion = self._gateway.chat(
            [SystemMessage(content=self.system_prompt()), *state["messages"]],
            model=state.get("model"),
            conversation_id=state.get("conversation_id"),
            assistant=self.name,
        )
        decision = parse_decision(completion.text)
        action = decision.get("action") if decision else None
        if isinstance(action, str) and action in self.tool_names:
            return {
                "action": {"name": action, "args": decision.get("args") or {}},
                "completion": completion,
            }
        reply = None
        if decision and isinstance(decision.get("reply"), str):
            reply = decision["reply"]
        return {"reply": reply or completion.text, "completion": completion}

    def _act(self, state: AgentState) -> AgentState:
        action = state.get("action") or {}
        name = str(action.get("name", ""))
        args = action.get("args") if isinstance(action.get("args"), dict) else {}
        tainted = bool(state.get("tainted"))
        previews = list(state.get("dry_run_previews", []))
        policy = getattr(self._services, "policy", None)
        audit = getattr(self._services, "audit", None)
        approvals = getattr(self._services, "approvals", None)
        spend = getattr(self._services, "spend_today", lambda _name: 0.0)
        decision = (
            policy.decide(
                self.name,
                name,
                args,
                tainted=tainted,
                workspace=args.get("workspace"),
                daily_spend=spend(self.name),
                dry_run=bool(state.get("dry_run")),
            )
            if policy is not None
            else Decision(True, False, "no policy")
        )
        reply: str | None = None
        if not decision.allowed:
            result = {"error": f"blocked by policy: {decision.reason}"}
            reply = f"I could not run {name}: {decision.reason}."
            self._audit(audit, "policy.denied", name, "denied", {"reason": decision.reason})
        elif state.get("dry_run"):
            result = {"dry_run": decision.preview}
            previews.append(decision.preview)
            reply = (
                f"Dry run: {name} would run with {json.dumps(args, sort_keys=True, default=str)}."
            )
            self._audit(audit, "policy.dry_run", name, "ok", decision.preview)
        elif decision.requires_approval and approvals is not None:
            approval = approvals.create(
                assistant=self.name,
                action=name,
                args=args,
                reason=decision.reason,
                conversation_id=state.get("conversation_id"),
            )
            result = {
                "approval_required": approval.id,
                "reason": decision.reason,
            }
            previews.append(decision.preview)
            reply = (
                f"{name} needs your approval before it runs "
                f"(approval {approval.id}): {decision.reason}."
            )
        else:
            result = tool_registry.execute(self._services, name, args)
            self._audit(audit, "tool.executed", name, "ok", {"args": args})
            if is_suspicious(json.dumps(result, default=str)):
                tainted = True
        completion = state.get("completion")
        described = tool_registry.describe_result(result)
        observation = HumanMessage(
            content=f"Tool result for {name}: {wrap_untrusted('tool', described)}"
        )
        messages = list(state["messages"])
        if completion is not None:
            messages.append(AIMessage(content=completion.text))
        messages.append(observation)
        update: AgentState = {
            "messages": messages,
            "steps": state.get("steps", 0) + 1,
            "action": None,
            "tools_used": [*state.get("tools_used", []), name],
            "tainted": tainted,
            "dry_run_previews": previews,
        }
        if reply is not None:
            update["reply"] = reply
        return update

    def _audit(
        self,
        audit: Any,
        action: str,
        target: str,
        outcome: str,
        detail: dict[str, Any],
    ) -> None:
        if audit is None:
            return
        with contextlib.suppress(Exception):
            audit.append(
                actor=self.name, action=action, target=target, outcome=outcome, detail=detail
            )

    def _respond(self, state: AgentState) -> AgentState:
        completion = self._gateway.chat(
            [
                SystemMessage(
                    content=self.system_prompt()
                    + "\n\nYou have used your tool steps. Answer now from what you know."
                ),
                *state["messages"],
            ],
            model=state.get("model"),
            conversation_id=state.get("conversation_id"),
            assistant=self.name,
        )
        return {"reply": completion.text, "completion": completion}


class ChatAssistant(Assistant):
    """General conversation with no side effects."""

    name = "chat"
    description = "A general assistant for questions and drafting."
    tool_names = (
        "create_note",
        "append_note",
        "find_notes",
        "read_file",
        "list_files",
        "write_file",
        "remember",
        "recall",
    )
    instructions = (
        "You are a local desktop assistant. Answer questions clearly and briefly. "
        "You can keep notes and remember facts; you cannot change tasks or the calendar."
    )


class PersonalAssistant(Assistant):
    """Remembers preferences and facts the user asks it to keep."""

    name = "personal"
    description = "Remembers preferences and facts, and recalls them later."
    tool_names = ("remember", "recall")
    instructions = (
        "You are the user's personal assistant. Remember what they ask you to remember, "
        "and use memories when they are relevant. Keep answers short unless asked for detail."
    )


class CalendarAssistant(Assistant):
    """Reads and changes the calendar through the calendar service."""

    name = "calendar"
    description = "Answers about the calendar and creates, moves or cancels events."
    tool_names = (
        "list_events",
        "create_event",
        "move_event",
        "cancel_event",
        "create_note",
        "append_note",
        "find_notes",
        "read_file",
        "list_files",
        "write_file",
        "remember",
        "recall",
    )
    instructions = (
        "You are the user's calendar assistant. Resolve relative dates against the current "
        "time in the user's time zone, ask only when an event is genuinely ambiguous, and "
        "never schedule on days the user asked you to keep free."
    )


class TaskAssistant(Assistant):
    """Reads and changes tasks through the task service."""

    name = "task"
    description = "Answers about tasks and creates or completes them."
    tool_names = (
        "list_tasks",
        "create_task",
        "complete_task",
        "read_file",
        "list_files",
        "write_file",
        "remember",
        "recall",
    )
    instructions = (
        "You are the user's task assistant. Keep task titles short and concrete, and "
        "confirm what you changed."
    )


def custom_assistant(
    row: Any,
    gateway: Gateway,
    services: Services,
    settings_provider: Callable[[], Settings] | None = None,
) -> Assistant:
    """Build a runnable assistant from a saved row."""
    tools = tuple(row.tools)
    if row.access == "read":
        # Read-only keeps the tools that cannot change anything.
        tools = tuple(name for name in tools if name.startswith(("list_", "find_", "recall")))
    elif row.access == "none":
        tools = ()

    class Built(Assistant):
        name = row.name
        description = row.description or "A custom assistant."
        tool_names = tools
        instructions = row.instructions

    return Built(gateway, services, settings_provider)


def build_assistants(
    gateway: Gateway,
    services: Services,
    settings_provider: Callable[[], Settings] | None = None,
    knowledge: Any = None,
) -> dict[str, Assistant]:
    """Return every built-in assistant by name, including the document ones."""
    built: list[Assistant] = [
        ChatAssistant(gateway, services, settings_provider),
        PersonalAssistant(gateway, services, settings_provider),
        CalendarAssistant(gateway, services, settings_provider),
        TaskAssistant(gateway, services, settings_provider),
    ]
    if knowledge is not None:
        from desktop_assistant.knowledge.assistants import build_knowledge_assistants

        built.extend(build_knowledge_assistants(gateway, services, knowledge, settings_provider))
    return {assistant.name: assistant for assistant in built}


def catalogue() -> list[dict[str, Any]]:
    """Describe the built-in assistants for the API."""
    return [
        {"name": "chat", "description": ChatAssistant.description},
        {"name": "personal", "description": PersonalAssistant.description},
        {"name": "calendar", "description": CalendarAssistant.description},
        {"name": "task", "description": TaskAssistant.description},
        {"name": "documents", "description": "Answers questions from your indexed files."},
        {
            "name": "research",
            "description": "Answers across documents and surfaces contradictions.",
        },
        {"name": "table", "description": "Answers questions about an indexed CSV or TSV."},
    ]


__all__ = [
    "Assistant",
    "AssistantReply",
    "CalendarAssistant",
    "ChatAssistant",
    "PersonalAssistant",
    "TaskAssistant",
    "build_assistants",
    "catalogue",
    "parse_decision",
    "to_langchain",
]
