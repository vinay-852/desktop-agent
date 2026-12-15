"""Document assistants: answers with sources, research with contradictions, tables."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from desktop_assistant.assistants.base import Assistant, AssistantReply
from desktop_assistant.config import Settings
from desktop_assistant.llm.gateway import Completion, Gateway
from desktop_assistant.services import Services


class KnowledgeAssistant(Assistant):
    """Answers from indexed documents instead of the tool loop."""

    mode = "documents"
    check_conflicts = False
    top_k: int | None = None
    instructions = "Answer from the user's documents, with citations."

    def __init__(
        self,
        gateway: Gateway,
        services: Services,
        settings_provider: Callable[[], Settings] | None,
        knowledge: Any,
    ) -> None:
        """Bind the assistant to the knowledge service."""
        super().__init__(gateway, services, settings_provider)
        self._knowledge = knowledge

    def _answer(
        self,
        message: str,
        history: list[Any],
        conversation_id: str,
        model: str | None,
        *,
        dry_run: bool = False,
    ) -> tuple[str, Completion | None, list[str], dict[str, Any]]:
        if self.mode == "table":
            answer = self._knowledge.table_answer(message, model=model)
        else:
            answer = self._knowledge.ask(
                message,
                model=model,
                check_conflicts=self.check_conflicts,
                k=self.top_k,
                assistant=self.name,
            )
        return (
            answer.text,
            answer.completion,
            [],
            {
                "sources": answer.sources,
                "conflicts": answer.conflicts,
                "warnings": answer.warnings,
            },
        )


class DocumentsAssistant(KnowledgeAssistant):
    """Questions over the user's indexed files."""

    name = "documents"
    description = "Answers questions from your indexed files, with sources."
    instructions = (
        "Answer only from the provided passages, cite them by number, and say when the "
        "documents do not contain the answer."
    )


class ResearchAssistant(KnowledgeAssistant):
    """Questions across several documents, surfacing disagreement."""

    name = "research"
    description = "Answers across documents and surfaces contradictions."
    check_conflicts = True
    top_k = 8
    instructions = (
        "Answer across several documents, cite each claim, and point out where sources "
        "disagree instead of choosing silently."
    )


class TableAssistant(KnowledgeAssistant):
    """Questions about an indexed CSV or TSV."""

    name = "table"
    description = "Answers questions about an indexed CSV or TSV."
    mode = "table"
    instructions = "Answer from the table only, using its exact column names."


def build_knowledge_assistants(
    gateway: Gateway,
    services: Services,
    knowledge: Any,
    settings_provider: Callable[[], Settings] | None = None,
) -> list[Assistant]:
    """Return the three document assistants."""
    return [
        DocumentsAssistant(gateway, services, settings_provider, knowledge),
        ResearchAssistant(gateway, services, settings_provider, knowledge),
        TableAssistant(gateway, services, settings_provider, knowledge),
    ]


__all__ = [
    "AssistantReply",
    "DocumentsAssistant",
    "KnowledgeAssistant",
    "ResearchAssistant",
    "TableAssistant",
    "build_knowledge_assistants",
]
