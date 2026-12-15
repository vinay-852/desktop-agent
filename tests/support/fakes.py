"""Fake chat models for tests: scripted answers, failures and token usage."""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from desktop_assistant.llm.providers import ProviderError


class FakeChatModel(BaseChatModel):
    """A model whose answers and failures are scripted by the test."""

    responses: list[str] = Field(default_factory=list)
    error_kinds: list[str | None] = Field(default_factory=list)
    usage_in: int = 0
    usage_out: int = 0
    calls: int = 0
    seen_messages: list[str] = Field(default_factory=list)
    seen_system: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        """Identify the model type to LangChain."""
        return "fake-scripted"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        self.seen_messages.append(str(messages[-1].content) if messages else "")
        if messages and messages[0].type == "system":
            self.seen_system.append(str(messages[0].content))
        if self.calls <= len(self.error_kinds) and self.error_kinds[self.calls - 1]:
            raise ProviderError(self.error_kinds[self.calls - 1] or "server_error", "fake failure")
        index = min(self.calls - 1, max(len(self.responses) - 1, 0))
        text = self.responses[index] if self.responses else ""
        usage = None
        if self.usage_in or self.usage_out:
            usage = {
                "input_tokens": self.usage_in,
                "output_tokens": self.usage_out,
                "total_tokens": self.usage_in + self.usage_out,
            }
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=text, usage_metadata=usage))]
        )
