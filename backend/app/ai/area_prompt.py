"""The prompt and the answer shape for checking one area photo against the
checklist. Built per photo from the kind of area and the checklist items that
apply to it - nothing else about the hospital goes to the model."""

from dataclasses import dataclass
from typing import Any

from app.ai.base import ImagePart, Part, TextPart

STATUSES = ("ok", "issue", "not_visible")
# Boxes are asked for on a 0-1000 grid, whatever the picture's size.
BOX_SCALE = 1000

SYSTEM_PROMPT = """\
You inspect one photograph of an area in a hospital against a checklist.

Rules:
- Judge only what is clearly visible in this photograph.
- If an item's subject is not in the frame, or you are not sure, answer \
"not_visible". Never guess. A wrong "issue" is worse than "not_visible".
- "ok" means the subject of the item is visible and you can see it is acceptable.
- "issue" means you can clearly see the problem the item describes.
- Do not describe, identify or comment on any person. Blurred patches are \
deliberate; ignore them.
- Reply with one JSON object in the required shape and nothing else.
- Give exactly one entry for every checklist code, in the order given."""


@dataclass(frozen=True)
class ChecklistEntry:
    """What the model is told about one checklist item."""

    code: str
    title: str
    visual_cues: str


# With only a few items (the "after" photo of one issue) every verdict says
# what was seen. With a whole checklist only the problems do: the answer is
# what takes the model's time, and "looks fine" thirty times over is most of it.
DESCRIBE_ALL_UP_TO = 3


def describes_all(items: int) -> bool:
    return items <= DESCRIBE_ALL_UP_TO


def build_parts(area_type_label: str, items: list[ChecklistEntry], image: bytes) -> list[Part]:
    lines = [f"Area type: {area_type_label}", "", "Checklist:"]
    for item in items:
        lines.append(f"- {item.code} | {item.title}")
        lines.append(f"  Look for: {item.visual_cues}")
    described = "For every code also" if describes_all(len(items)) else 'For an "issue" also'
    lines += [
        "",
        'Answer {"results": {<code>: {...}, ...}} with one entry for every code, in the '
        "order given. Each entry has:",
        '  status: "ok", "issue" or "not_visible"',
        "  confidence: 0.0 to 1.0 - how sure you are of that status",
        f"{described}:",
        "  seen: at most 20 words on what you saw",
        f"  box: [x1, y1, x2, y2] around the problem, on a 0-{BOX_SCALE} scale where "
        f"[0, 0] is the top-left corner and [{BOX_SCALE}, {BOX_SCALE}] the bottom-right"
        + (' (null unless status is "issue")' if describes_all(len(items)) else ""),
    ]
    return [TextPart("\n".join(lines)), ImagePart(image)]


def output_schema(codes: list[str]) -> dict[str, Any]:
    """One entry per code, each code a required key: the shape itself rules
    out a skipped, repeated or invented item."""
    confidence = {"type": "number", "minimum": 0, "maximum": 1}
    box = {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
    issue = {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["issue"]},
            "confidence": confidence,
            "seen": {"type": "string"},
            "box": box,
        },
        "required": ["status", "confidence", "seen", "box"],
        "additionalProperties": False,
    }
    fine: dict[str, Any] = {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["ok", "not_visible"]},
            "confidence": confidence,
        },
        "required": ["status", "confidence"],
        "additionalProperties": False,
    }
    if describes_all(len(codes)):
        fine["properties"]["seen"] = {"type": "string"}
        fine["required"] = ["status", "confidence", "seen"]
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "object",
                "properties": {code: {"anyOf": [fine, issue]} for code in codes},
                "required": list(codes),
                "additionalProperties": False,
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }
