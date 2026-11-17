"""Strict validation of the vision model's reply."""

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.prompt import FieldSpec
from app.models.enums import FieldType


class MalformedOutput(Exception):
    """The reply is not the JSON object that was asked for."""


class _Field(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: Any = None
    confidence: float = Field(ge=0, le=1)


class _Category(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str | None = None
    confidence: float = Field(ge=0, le=1)


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")
    fields: dict[str, _Field | None]
    category: _Category | None = None


@dataclass(frozen=True)
class Extracted:
    value: Any
    confidence: float


@dataclass
class ParsedReply:
    fields: dict[str, Extracted] = field(default_factory=dict)
    category_code: str | None = None
    category_confidence: float | None = None


MIN_CONFIDENCE = 0.1
# Things models write instead of null.
_NON_VALUES = {"", "null", "none", "n/a", "na", "unknown", "not visible", "not found", "-", "?"}
_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _load_json(text: str) -> Any:
    text = _THINKING.sub("", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise MalformedOutput("the reply contains no JSON object")
    try:
        # Slicing to the outermost braces tolerates ```json fences and stray prose.
        return json.loads(text[start : end + 1])
    except ValueError as exc:
        raise MalformedOutput(f"the reply is not valid JSON ({exc})") from exc


def coerce_value(spec: FieldSpec, value: Any) -> Any:
    """The value in the field's type, or None if it is not usable. A value of
    the wrong type is dropped rather than repaired: no guessing."""
    if value is None or (isinstance(value, str) and value.strip().lower() in _NON_VALUES):
        return None
    if isinstance(value, str):
        value = value.strip()

    match spec.field_type:
        case FieldType.TEXT:
            if isinstance(value, bool):
                return None
            if isinstance(value, int):  # an all-digit serial number sent as a number
                return str(value)
            return value[:500] if isinstance(value, str) else None
        case FieldType.NUMBER:
            if isinstance(value, bool):
                return None
            if isinstance(value, str):
                if not _NUMBER.fullmatch(value):
                    return None
                value = float(value)
            if isinstance(value, int | float):
                return int(value) if float(value).is_integer() else float(value)
            return None
        case FieldType.DATE:
            try:
                return date.fromisoformat(value).isoformat() if isinstance(value, str) else None
            except ValueError:
                return None
        case FieldType.SELECT:
            if not isinstance(value, str):
                return None
            return next((o for o in spec.options if o.lower() == value.lower()), None)
        case FieldType.BOOLEAN:
            return value if isinstance(value, bool) else None
    return None


def parse_reply(text: str, specs: list[FieldSpec], category_codes: list[str]) -> ParsedReply:
    """Raises MalformedOutput if the reply's structure is wrong (the caller
    retries). Individual values that fail their field's type are dropped."""
    try:
        reply = _Reply.model_validate(_load_json(text))
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors()[:5]
        )
        raise MalformedOutput(f"the JSON does not match the required shape ({problems})") from exc

    parsed = ParsedReply()
    by_key = {spec.key: spec for spec in specs}
    for key, raw in reply.fields.items():
        spec = by_key.get(key)
        if spec is None or raw is None:  # fields that were not asked for are ignored
            continue
        value = coerce_value(spec, raw.value)
        # A value the model itself gives (almost) no confidence is a guess or a
        # placeholder, not a reading: leave the field for the user.
        if value is not None and raw.confidence >= MIN_CONFIDENCE:
            parsed.fields[key] = Extracted(value, raw.confidence)

    if reply.category and reply.category.code:
        code = next(
            (c for c in category_codes if c.lower() == reply.category.code.strip().lower()), None
        )
        if code:
            parsed.category_code = code
            parsed.category_confidence = reply.category.confidence
    return parsed


def values_match(a: Any, b: Any) -> bool:
    """Equality as a person would judge it: case and surrounding space do not
    matter for text; 24 equals 24.0 and "24"."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().casefold() == str(b).strip().casefold()
