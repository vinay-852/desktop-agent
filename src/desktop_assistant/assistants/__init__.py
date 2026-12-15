"""The first assistants: chat, personal, calendar and task."""

from __future__ import annotations

from desktop_assistant.assistants.base import (
    Assistant,
    AssistantReply,
    CalendarAssistant,
    ChatAssistant,
    PersonalAssistant,
    TaskAssistant,
    build_assistants,
    catalogue,
    parse_decision,
)
from desktop_assistant.assistants.tools import TOOLS, execute
from desktop_assistant.assistants.tools import catalogue as tool_catalogue

__all__ = [
    "TOOLS",
    "Assistant",
    "AssistantReply",
    "CalendarAssistant",
    "ChatAssistant",
    "PersonalAssistant",
    "TaskAssistant",
    "build_assistants",
    "catalogue",
    "execute",
    "parse_decision",
    "tool_catalogue",
]
