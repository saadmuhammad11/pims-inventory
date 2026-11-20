"""Checking one area photo: build the prompt, ask the vision model, validate,
retry once. Pure - no database - so the worker and the evaluation script run
exactly the same code.
"""

import time
from dataclasses import dataclass

import structlog

from app.ai.area_parsing import ItemResult, parse_area_reply
from app.ai.area_prompt import SYSTEM_PROMPT, ChecklistEntry, build_parts, output_schema
from app.ai.base import ProviderError, TextPart, VisionExtractor
from app.ai.parsing import MalformedOutput

log = structlog.get_logger(__name__)

TOKENS_BASE = 200
TOKENS_PER_ITEM = 90


class AnalysisFailed(Exception):
    """The model answered, twice, with something that could not be used."""


@dataclass(frozen=True)
class PhotoAnalysis:
    results: dict[str, ItemResult]  # by checklist code, in checklist order
    attempts: int
    seconds: float


def analyse_photo(
    *,
    image: bytes,
    area_type_label: str,
    items: list[ChecklistEntry],
    vision: VisionExtractor,
    timeout: float,
) -> PhotoAnalysis:
    """`image` must already have its faces blurred. Raises AnalysisFailed
    (unusable answers), or ProviderError / ExtractionTimeout (the model server
    could not be reached or took too long - worth trying again later)."""
    if not items:
        return PhotoAnalysis(results={}, attempts=0, seconds=0.0)
    started = time.monotonic()
    codes = [item.code for item in items]
    schema = output_schema(codes)
    parts = build_parts(area_type_label, items, image)

    problem: str | None = None
    for attempt in (1, 2):  # one retry on malformed output
        request = parts
        if problem:
            request = [
                *parts,
                TextPart(
                    f"Your previous reply could not be used: {problem}. Reply again with only "
                    "the JSON object, one result for every checklist code."
                ),
            ]
        left = timeout - (time.monotonic() - started)
        if left <= 0:
            raise ProviderError("time budget used up")
        reply = vision.generate(
            SYSTEM_PROMPT,
            request,
            json_schema=schema,
            timeout=left,
            # One result per item; a cut-off answer would be malformed.
            max_output_tokens=TOKENS_BASE + TOKENS_PER_ITEM * len(items),
        )
        try:
            results = parse_area_reply(reply, codes)
        except MalformedOutput as exc:
            problem = str(exc)
            log.warning(
                "area_analysis_malformed", model=vision.model, attempt=attempt, problem=problem
            )
            continue
        return PhotoAnalysis(results, attempts=attempt, seconds=time.monotonic() - started)

    raise AnalysisFailed(f"The model's answer was not valid after a retry: {problem}")
