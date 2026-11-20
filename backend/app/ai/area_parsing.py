"""Strict validation of the model's verdict on an area photo.

Unlike auto-fill, nothing here is dropped quietly: the checklist is the
contract, and an answer that skips an item, invents one, or flags an issue
without saying what and where is sent back (once) and then refused. The
answer is an object keyed by checklist code; only an "issue" has to carry
"seen" and "box" (see area_prompt). A missing verdict
must never read as "ok".
"""

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.area_prompt import BOX_SCALE, STATUSES
from app.ai.parsing import MalformedOutput, _load_json

MAX_SEEN_CHARS = 240
# A model may overshoot the grid by a hair; more than this is a wrong answer.
BOX_TOLERANCE = 0.02 * BOX_SCALE


class _Result(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str
    confidence: float = Field(ge=0, le=1)
    seen: str = ""
    box: list[float] | None = None


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")
    results: dict[str, _Result]  # by checklist code


@dataclass(frozen=True)
class Box:
    """A region of the picture as fractions of its width and height."""

    x: float
    y: float
    width: float
    height: float

    def as_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


@dataclass(frozen=True)
class ItemResult:
    status: str  # ok | issue | not_visible
    confidence: float
    seen: str
    box: Box | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "confidence": self.confidence,
            "seen": self.seen,
            "box": self.box.as_dict() if self.box else None,
        }


def _box(code: str, raw: list[float] | None) -> Box:
    if raw is None or len(raw) != 4:
        raise MalformedOutput(f'{code}: status "issue" needs a box [x1, y1, x2, y2]')
    low, high = -BOX_TOLERANCE, BOX_SCALE + BOX_TOLERANCE
    if any(not low <= value <= high for value in raw):
        raise MalformedOutput(f"{code}: the box must be on the 0-{BOX_SCALE} scale")
    x1, y1, x2, y2 = (min(max(value, 0), BOX_SCALE) / BOX_SCALE for value in raw)
    if x2 <= x1 or y2 <= y1:
        raise MalformedOutput(f"{code}: the box is empty (x2 must exceed x1, y2 exceed y1)")
    return Box(round(x1, 4), round(y1, 4), round(x2 - x1, 4), round(y2 - y1, 4))


def parse_area_reply(reply: str, codes: list[str]) -> dict[str, ItemResult]:
    """One validated result per checklist code, in checklist order. Raises
    MalformedOutput with a reason the model can act on."""
    data = _load_json(reply)
    try:
        parsed = _Reply.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise MalformedOutput(f"wrong structure at {where}: {first['msg']}") from exc

    results: dict[str, ItemResult] = {}
    for key, result in parsed.results.items():
        code = key.strip().upper()
        if code not in codes:
            raise MalformedOutput(f"{code} is not a code in the checklist")
        if code in results:
            raise MalformedOutput(f"{code} was answered more than once")
        if result.status not in STATUSES:
            raise MalformedOutput(f'{code}: status must be "ok", "issue" or "not_visible"')
        seen = " ".join(result.seen.split())[:MAX_SEEN_CHARS]
        if result.status == "issue":
            if not seen:
                raise MalformedOutput(f'{code}: status "issue" needs a short description in "seen"')
            box: Box | None = _box(code, result.box)
        else:
            box = None
        results[code] = ItemResult(result.status, result.confidence, seen, box)

    missing = [code for code in codes if code not in results]
    if missing:
        raise MalformedOutput(f"no result for {', '.join(missing[:5])}")
    return {code: results[code] for code in codes}
