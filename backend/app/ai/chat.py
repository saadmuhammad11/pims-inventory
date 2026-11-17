"""Text chat with a model served on this machine (used by the assistant, ANA).

Transport only, like the other providers: messages in, raw text out. The reply
is constrained to a JSON schema, which works on any OpenAI-compatible server -
it does not need the server's own tool-calling support to be switched on.
"""

import json
from collections.abc import Iterator
from typing import Any, Protocol

import httpx

from app.ai.base import ExtractionTimeout, ProviderError
from app.ai.providers import _HttpProvider


class ChatModel(Protocol):
    model: str

    def complete(
        self, messages: list[dict[str, str]], *, json_schema: dict[str, Any], timeout: float
    ) -> str: ...

    def stream(
        self, messages: list[dict[str, str]], *, json_schema: dict[str, Any], timeout: float
    ) -> Iterator[str]: ...


class OpenAICompatibleChat(_HttpProvider):
    """Any server with POST /chat/completions (vLLM, llama.cpp, NIM, ...)."""

    def _payload(self, messages: list[dict[str, str]], json_schema: dict[str, Any]) -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 2500,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "assistant_step", "schema": json_schema},
            },
            "chat_template_kwargs": {"enable_thinking": False},
        }

    def complete(
        self, messages: list[dict[str, str]], *, json_schema: dict[str, Any], timeout: float
    ) -> str:
        payload = self._payload(messages, json_schema)
        body = self._json(self._post("/chat/completions", payload, timeout))
        return body["choices"][0]["message"]["content"] or ""

    def stream(
        self, messages: list[dict[str, str]], *, json_schema: dict[str, Any], timeout: float
    ) -> Iterator[str]:
        """The reply piece by piece, as the model writes it (server-sent events)."""
        payload = self._payload(messages, json_schema) | {"stream": True}
        try:
            with self._client.stream(
                "POST", "/chat/completions", json=payload, timeout=timeout
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    raise ProviderError(
                        f"{self.model} returned HTTP {response.status_code}: {response.text[:300]}"
                    )
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        choices = json.loads(data).get("choices") or []
                    except ValueError:
                        continue
                    piece = choices[0].get("delta", {}).get("content") if choices else None
                    if piece:
                        yield piece
        except httpx.TimeoutException as exc:
            raise ExtractionTimeout(f"{self.model} did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Cannot reach {self.model}: {exc}") from exc
