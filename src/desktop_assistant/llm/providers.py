"""A provider-independent chat model for OpenAI-compatible endpoints.

Implemented as a LangChain ``BaseChatModel`` so it composes with runnables, fake models
in tests and the LangGraph assistants, while the HTTP itself stays small and stdlib.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ProviderError(Exception):
    """A model call failed, with a kind the gateway can act on."""

    def __init__(self, kind: str, message: str) -> None:
        """Carry the failure kind and a message that never contains a key."""
        self.kind = kind
        super().__init__(message)


def classify_status(status: int) -> str:
    """Map an HTTP status to a failure kind."""
    if status == 429:
        return "rate_limit"
    if status in (401, 402, 403):
        return "auth"
    if 500 <= status < 600:
        return "server_error"
    if status in (400, 404, 409, 422):
        return "invalid_request"
    return "server_error"


def _role(message: BaseMessage) -> str:
    role = message.type
    return {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}.get(
        role, "user"
    )


def _text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return str(content)


class HttpChatModel(BaseChatModel):
    """Call any OpenAI-compatible ``/chat/completions`` endpoint."""

    model_id: str
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    timeout_s: float = 60.0

    @property
    def _llm_type(self) -> str:
        """Identify the model type to LangChain."""
        return "http-openai-compatible"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": _role(message), "content": _text(message)} for message in messages
            ],
        }
        if kwargs.get("temperature") is not None:
            payload["temperature"] = kwargs["temperature"]
        if kwargs.get("max_tokens"):
            payload["max_tokens"] = kwargs["max_tokens"]
        if stop:
            payload["stop"] = stop
        request = urllib.request.Request(
            f"{self.base_url.rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                # Some providers sit behind Cloudflare, which rejects the default
                # urllib user agent with HTTP 403 / error 1010.
                "User-Agent": "desktop-assistant/0.1",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                body = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode()[:300]
            except Exception:
                detail = ""
            raise ProviderError(
                classify_status(exc.code), f"HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise ProviderError("timeout", "the provider did not answer in time") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ProviderError("timeout", "the provider did not answer in time") from exc
            raise ProviderError(
                "connection", f"could not reach the provider: {exc.reason}"
            ) from exc
        choices = body.get("choices") or []
        if not choices:
            raise ProviderError("server_error", "the provider returned no choices")
        text = (choices[0].get("message") or {}).get("content") or ""
        usage = body.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        message = AIMessage(
            content=text,
            usage_metadata={
                "input_tokens": tokens_in,
                "output_tokens": tokens_out,
                "total_tokens": tokens_in + tokens_out,
            }
            if tokens_in or tokens_out
            else None,
            response_metadata={"model": self.model_id, "raw_usage": usage},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class HttpEmbeddingModel:
    """Call an OpenAI-compatible ``/embeddings`` endpoint."""

    def __init__(
        self,
        model_id: str,
        base_url: str,
        api_key: str,
        timeout_s: float = 60.0,
    ) -> None:
        """Configure the endpoint."""
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        """Return one vector per text and the reported prompt tokens."""
        request = urllib.request.Request(
            f"{self.base_url}/embeddings",
            data=json.dumps({"model": self.model_id, "input": texts}).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                # Some providers sit behind Cloudflare, which rejects the default
                # urllib user agent with HTTP 403 / error 1010.
                "User-Agent": "desktop-assistant/0.1",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                body = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode()[:300]
            except Exception:
                detail = ""
            raise ProviderError(
                classify_status(exc.code), f"HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise ProviderError("timeout", "the provider did not answer in time") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ProviderError("timeout", "the provider did not answer in time") from exc
            raise ProviderError(
                "connection", f"could not reach the provider: {exc.reason}"
            ) from exc
        data = body.get("data") or []
        if len(data) != len(texts):
            raise ProviderError("server_error", "the provider returned the wrong number of vectors")
        vectors = [
            item.get("embedding") or []
            for item in sorted(data, key=lambda item: item.get("index", 0))
        ]
        tokens = int((body.get("usage") or {}).get("prompt_tokens") or 0)
        return vectors, tokens
