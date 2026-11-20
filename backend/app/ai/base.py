"""Provider interfaces for the AI auto-fill pipeline.

Business logic (prompt building, validation, retry, timeouts) lives in
app.ai.pipeline and only ever talks to these two protocols. Supporting a new
model server means adding a class in app.ai.providers and registering it in
app.ai.__init__ - nothing else changes.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from app.models.enums import PhotoKind


class ProviderError(Exception):
    """The model server could not be reached or returned an error."""


class ExtractionTimeout(Exception):
    """The time budget for an extraction ran out."""


@dataclass(frozen=True)
class ImageInput:
    data: bytes  # JPEG
    kind: PhotoKind


@dataclass(frozen=True)
class TextPart:
    text: str


@dataclass(frozen=True)
class ImagePart:
    data: bytes  # JPEG


Part = TextPart | ImagePart


class VisionExtractor(Protocol):
    """A vision-language model that answers a prompt about some images."""

    model: str

    def generate(
        self,
        system: str,
        parts: list[Part],
        *,
        json_schema: dict[str, Any],
        timeout: float,
        max_output_tokens: int | None = None,
    ) -> str:
        """Returns the model's raw text reply (expected to be JSON; the caller
        validates it). Raises ProviderError or ExtractionTimeout.
        `max_output_tokens` raises the provider's default limit for callers
        that expect a long answer (a whole checklist)."""
        ...


class OcrEngine(Protocol):
    """Reads the text on one image."""

    model: str

    def read_text(self, image: bytes, *, timeout: float) -> str:
        """Returns the text found, or "" if none. Raises ProviderError or
        ExtractionTimeout."""
        ...
