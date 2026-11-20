"""Model-server clients. All of them talk to servers on this machine only
(see the URL check in app.core.config)."""

import base64
from typing import Any

import httpx

from app.ai.base import ExtractionTimeout, ImagePart, Part, ProviderError, TextPart

MAX_OUTPUT_TOKENS = 1500


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _data_url(data: bytes) -> str:
    return f"data:image/jpeg;base64,{_b64(data)}"


class _HttpProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(base_url=base_url, headers=headers, transport=transport)

    def _post(self, path: str, payload: dict[str, Any], timeout: float) -> httpx.Response:
        try:
            return self._client.post(path, json=payload, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise ExtractionTimeout(f"{self.model} did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Cannot reach {self.model}: {exc}") from exc

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code >= 400:
            raise ProviderError(
                f"{self.model} returned HTTP {response.status_code}: {response.text[:300]}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(f"{self.model} returned a non-JSON response") from exc


class OpenAICompatibleVision(_HttpProvider):
    """Any server with an OpenAI-style /chat/completions endpoint: vLLM,
    llama.cpp, LM Studio, Ollama's /v1, NVIDIA NIM. `base_url` includes /v1."""

    def __init__(self, *args: Any, json_mode: str = "json_schema", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._json_mode = json_mode

    def generate(
        self,
        system: str,
        parts: list[Part],
        *,
        json_schema: dict[str, Any],
        timeout: float,
        max_output_tokens: int | None = None,
    ) -> str:
        content: list[dict[str, Any]] = []
        for part in parts:
            if isinstance(part, TextPart):
                content.append({"type": "text", "text": part.text})
            elif isinstance(part, ImagePart):
                content.append({"type": "image_url", "image_url": {"url": _data_url(part.data)}})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "temperature": 0,
            "max_tokens": max_output_tokens or MAX_OUTPUT_TOKENS,
        }
        if self._json_mode == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "schema": json_schema},
            }
        elif self._json_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}

        response = self._post("/chat/completions", payload, timeout)
        if response.status_code == 400 and "response_format" in payload:
            # Server does not support this JSON mode; the prompt alone still
            # asks for JSON and the reply is validated either way.
            del payload["response_format"]
            response = self._post("/chat/completions", payload, timeout)
        try:
            return self._json(response)["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.model} returned an unexpected response shape") from exc


class OllamaVision(_HttpProvider):
    """Ollama's native /api/chat. `base_url` is the server root (no /v1)."""

    def __init__(self, *args: Any, json_mode: str = "json_schema", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._json_mode = json_mode

    def generate(
        self,
        system: str,
        parts: list[Part],
        *,
        json_schema: dict[str, Any],
        timeout: float,
        max_output_tokens: int | None = None,
    ) -> str:
        # Ollama takes one text block plus a list of images, in order.
        text = "\n\n".join(part.text for part in parts if isinstance(part, TextPart))
        images = [_b64(part.data) for part in parts if isinstance(part, ImagePart)]
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": text, "images": images},
            ],
            "stream": False,
            "options": {"temperature": 0, "num_predict": max_output_tokens or MAX_OUTPUT_TOKENS},
        }
        if self._json_mode == "json_schema":
            payload["format"] = json_schema
        elif self._json_mode == "json_object":
            payload["format"] = "json"
        try:
            return self._json(self._post("/api/chat", payload, timeout))["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"{self.model} returned an unexpected response shape") from exc


class OpenAICompatibleOcr(_HttpProvider):
    """OCR models served behind /chat/completions (e.g. PaddleOCR-VL on vLLM):
    one image plus a short task prompt in, plain text out."""

    def __init__(self, *args: Any, prompt: str = "OCR:", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._prompt = prompt

    def read_text(self, image: bytes, *, timeout: float) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": _data_url(image)}},
                        {"type": "text", "text": self._prompt},
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 1024,
        }
        try:
            content = self._json(self._post("/chat/completions", payload, timeout))["choices"][0][
                "message"
            ]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.model} returned an unexpected response shape") from exc
        return (content or "").strip()
