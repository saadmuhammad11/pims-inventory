"""The extraction pipeline: OCR the label photo, then ask the vision model.

Pure logic - no database, no HTTP framework - so the API job runner and the
evaluation script share exactly the same code path.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import structlog

from app.ai.base import (
    ExtractionTimeout,
    ImageInput,
    OcrEngine,
    ProviderError,
    TextPart,
    VisionExtractor,
)
from app.ai.parsing import Extracted, MalformedOutput, parse_reply
from app.ai.prompt import SYSTEM_PROMPT, build_parts, field_specs, output_schema
from app.models.category import Category
from app.models.enums import PhotoKind

log = structlog.get_logger(__name__)

MAX_OCR_IMAGES = 2
OCR_BUDGET_SHARE = 0.3  # OCR may use at most this share of the total time
UNCORROBORATED_SERIAL_CONFIDENCE = 0.5


class ExtractionFailed(Exception):
    """The vision model could not produce a usable answer."""


@dataclass
class Outcome:
    fields: dict[str, Extracted] = field(default_factory=dict)
    category_code: str | None = None
    category_confidence: float | None = None
    ocr_text: str = ""
    attempts: int = 0


def _alnum(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def _check_serial_against_ocr(outcome: Outcome) -> None:
    """A serial number is the easiest value to get subtly wrong. If the OCR
    engine read the label and the model's serial number is not in that text,
    the two disagree: keep the value but mark it low-confidence so the user is
    told to check it."""
    serial = outcome.fields.get("serial_number")
    if serial is None or not outcome.ocr_text:
        return
    if _alnum(str(serial.value)) not in _alnum(outcome.ocr_text):
        outcome.fields["serial_number"] = Extracted(
            serial.value, min(serial.confidence, UNCORROBORATED_SERIAL_CONFIDENCE)
        )


def run_extraction(
    *,
    images: list[ImageInput],
    category: Category | None,
    all_categories: list[Category],
    vision: VisionExtractor,
    ocr: OcrEngine | None,
    timeout: float,
    on_stage: Callable[[str], None] = lambda stage: None,
) -> Outcome:
    """Raises ExtractionTimeout or ExtractionFailed; never anything else that
    is model-related. When `category` is None the model is also asked to
    suggest one from `all_categories`."""
    deadline = time.monotonic() + timeout

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ExtractionTimeout("time budget used up")
        return left

    outcome = Outcome()

    # 1. OCR the label photos. Best effort: the vision model can work without it.
    labels = [image for image in images if image.kind == PhotoKind.LABEL][:MAX_OCR_IMAGES]
    if ocr is not None and labels:
        on_stage("ocr")
        texts = []
        for image in labels:
            try:
                texts.append(
                    ocr.read_text(image.data, timeout=min(remaining(), timeout * OCR_BUDGET_SHARE))
                )
            except (ProviderError, ExtractionTimeout) as exc:
                log.warning("ai_ocr_failed", model=ocr.model, error=str(exc))
        outcome.ocr_text = "\n".join(text for text in texts if text).strip()[:4000]

    # 2. Vision model on all photos, with the OCR text as extra context.
    on_stage("vision")
    specs = field_specs(category)
    candidates = [] if category is not None else all_categories
    category_codes = [candidate.code for candidate in candidates]
    schema = output_schema(specs, category_codes)
    parts = build_parts(
        specs, images, category=category, candidate_categories=candidates, ocr_text=outcome.ocr_text
    )

    problem: str | None = None
    for attempt in (1, 2):  # one retry on malformed output
        outcome.attempts = attempt
        request_parts = parts
        if problem:
            request_parts = [
                *parts,
                TextPart(
                    f"Your previous reply could not be used: {problem}. "
                    "Reply again with only the JSON object in the required shape."
                ),
            ]
        try:
            reply = vision.generate(
                SYSTEM_PROMPT, request_parts, json_schema=schema, timeout=remaining()
            )
        except ProviderError as exc:
            raise ExtractionFailed(str(exc)) from exc
        try:
            parsed = parse_reply(reply, specs, category_codes)
        except MalformedOutput as exc:
            problem = str(exc)
            log.warning("ai_malformed_output", model=vision.model, attempt=attempt, problem=problem)
            continue
        outcome.fields = parsed.fields
        outcome.category_code = parsed.category_code
        outcome.category_confidence = parsed.category_confidence
        _check_serial_against_ocr(outcome)
        return outcome

    raise ExtractionFailed(f"The model's answer was not valid after a retry: {problem}")
