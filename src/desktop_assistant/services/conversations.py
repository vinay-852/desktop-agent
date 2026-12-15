"""Conversation rules: a thread and its messages, kept after a restart."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from desktop_assistant.errors import ValidationError
from desktop_assistant.services.base import Service, require_choice, require_text
from desktop_assistant.storage.models import ChangeRecord, Conversation, Message

ROLES: tuple[str, ...] = ("user", "assistant", "system", "tool")


class ConversationService(Service):
    """Create conversations and append messages to them."""

    def create(self, *, title: Any = "", actor: str | None = None) -> Conversation:
        """Start a conversation."""
        conversation = self.storage.conversations.create(
            actor=actor,
            title=require_text(title, "title", max_length=200, allow_empty=True),
        )
        self._publish("conversation.created", {"conversation": asdict(conversation)})
        return conversation

    def get(self, conversation_id: str) -> Conversation:
        """Return one conversation or raise ``NotFoundError``."""
        return self.storage.conversations.require(conversation_id)

    def list(self, *, limit: int = 50, offset: int = 0) -> list[Conversation]:
        """List conversations, most recently changed first."""
        return self.storage.conversations.list(limit=limit, offset=offset)

    def add_message(
        self,
        conversation_id: str,
        *,
        role: str,
        content: Any,
        actor: str | None = None,
    ) -> Message:
        """Append one message to a conversation."""
        message = self.storage.messages.create(
            actor=actor,
            conversation_id=conversation_id,
            role=require_choice(role, "role", ROLES),
            content=require_text(content, "content", max_length=1_000_000, strip=False),
        )
        self._publish(
            "conversation.message",
            {"conversation_id": conversation_id, "message": asdict(message)},
        )
        return message

    def messages(self, conversation_id: str, *, limit: int = 200) -> list[Message]:
        """Return a conversation's messages, oldest first."""
        self.get(conversation_id)
        messages = self.storage.messages.list(
            conversation_id=conversation_id,
            limit=limit,
            order_by="created_at",
            descending=False,
        )
        return messages

    def history(self, conversation_id: str) -> list[ChangeRecord]:
        """Return the change history of a conversation."""
        return self.storage.conversations.history(conversation_id)

    def delete(self, conversation_id: str, *, actor: str | None = None) -> Conversation:
        """Soft-delete a conversation and its messages."""
        conversation = self.storage.conversations.delete(conversation_id, actor=actor)
        self._publish("conversation.deleted", {"conversation": asdict(conversation)})
        return conversation

    def restore(self, conversation_id: str, *, actor: str | None = None) -> Conversation:
        """Bring a deleted conversation and its messages back."""
        conversation = self.storage.conversations.restore(conversation_id, actor=actor)
        self._publish("conversation.restored", {"conversation": asdict(conversation)})
        return conversation


def validate_role(role: Any) -> str:
    """Expose role validation for callers that build messages themselves."""
    return require_choice(role, "role", ROLES)


__all__ = ["ROLES", "ConversationService", "ValidationError", "validate_role"]
