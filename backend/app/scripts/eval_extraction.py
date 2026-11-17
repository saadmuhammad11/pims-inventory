"""Measure AI auto-fill accuracy on a folder of test photos with known values.

    make eval-ai dir=eval_data
    make eval-ai dir=eval_data args="--model qwen2.5-vl --base-url http://host.docker.internal:8001/v1"

Folder layout (inside backend/, so the container can see it):

    eval_data/
      monitor-01/
        label.jpg          files whose name starts with "label" are label photos,
        front.jpg          everything else is a photo of the whole item
        expected.json

expected.json:

    {
      "category": "ITE",
      "fields": {
        "manufacturer": "Samsung",
        "model": "S24R350",
        "serial_number": "0ABC3HDN700123",
        "custom.screen_size": 24,
        "name": null
      }
    }

Only the fields listed are scored. A value means "the model should read
this"; null means "this is NOT readable in the photos, the model must leave
it empty" - which is how invented values are caught.

Runs the same pipeline as the app (same prompt, validation and retry). Model
settings default to .env; the flags override them so models can be compared
without editing it. Nothing is written to the database.
"""

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.ai import OCR_PROVIDERS, VISION_PROVIDERS
from app.ai.base import ExtractionTimeout, ImageInput
from app.ai.parsing import values_match
from app.ai.pipeline import ExtractionFailed, run_extraction
from app.core.config import Settings, get_settings
from app.db.session import get_sessionmaker
from app.models import Category
from app.models.enums import PhotoKind
from app.services.ai_extraction import prepare_image
from app.services.photos import InvalidImage, process_image

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass
class FieldScore:
    correct: int = 0  # expected a value, got it
    wrong: int = 0  # expected a value, got a different one
    missed: int = 0  # expected a value, got nothing
    invented: int = 0  # expected nothing, got a value
    correct_empty: int = 0  # expected nothing, got nothing
    confidence_when_right: list[float] = field(default_factory=list)
    confidence_when_not: list[float] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.correct + self.wrong + self.missed + self.invented + self.correct_empty

    @property
    def accuracy(self) -> float | None:
        """Share of cases where the form would have ended up right untouched."""
        return (self.correct + self.correct_empty) / self.total if self.total else None

    @property
    def precision(self) -> float | None:
        """When the model gave a value, how often it was right."""
        answered = self.correct + self.wrong + self.invented
        return self.correct / answered if answered else None


def load_images(case_dir: Path, max_images: int) -> list[ImageInput]:
    images = []
    paths = sorted(p for p in case_dir.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    # Same order as the app: label photos first.
    paths.sort(key=lambda p: not p.name.lower().startswith("label"))
    for path in paths[:max_images]:
        kind = PhotoKind.LABEL if path.name.lower().startswith("label") else PhotoKind.PRODUCT
        # Same processing as an upload: orient, resize, re-encode.
        images.append(prepare_image(process_image(path.read_bytes()).main, kind))
    return images


def build_providers(settings: Settings, args: argparse.Namespace) -> tuple[Any, Any]:
    provider = args.provider or settings.ai_vlm_provider
    base_url = args.base_url or settings.ai_vlm_base_url
    model = args.model or settings.ai_vlm_model
    if not (provider and base_url and model):
        sys.exit(
            "No vision model configured. Set AI_VLM_PROVIDER / AI_VLM_BASE_URL / AI_VLM_MODEL "
            "in .env, or pass --provider, --base-url and --model."
        )
    # Re-validates the "local addresses only" rule for URLs given on the command line.
    checked = Settings(ai_vlm_base_url=base_url, ai_ocr_base_url=args.ocr_base_url or "")
    vision = VISION_PROVIDERS[provider](
        checked.ai_vlm_base_url, model, settings.ai_vlm_api_key, json_mode=settings.ai_vlm_json_mode
    )

    ocr = None
    ocr_base_url = checked.ai_ocr_base_url or settings.ai_ocr_base_url
    ocr_model = args.ocr_model or settings.ai_ocr_model
    if not args.no_ocr and ocr_base_url and ocr_model:
        ocr = OCR_PROVIDERS["openai_compatible"](
            ocr_base_url, ocr_model, settings.ai_ocr_api_key, prompt=settings.ai_ocr_prompt
        )
    return vision, ocr


def percent(value: float | None) -> str:
    return "   -" if value is None else f"{value * 100:3.0f}%"


def mean(values: list[float]) -> str:
    return "   -" if not values else f"{statistics.fmean(values):.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--provider", choices=sorted(VISION_PROVIDERS))
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--ocr-base-url")
    parser.add_argument("--ocr-model")
    parser.add_argument("--no-ocr", action="store_true", help="vision model only")
    parser.add_argument(
        "--suggest-category",
        action="store_true",
        help="do not tell the model the category; score its suggestion instead",
    )
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--json", type=Path, help="also write full results to this file")
    args = parser.parse_args()

    settings = get_settings()
    vision, ocr = build_providers(settings, args)
    timeout = args.timeout or settings.ai_extraction_timeout_seconds
    threshold = settings.ai_low_confidence_threshold

    case_dirs = sorted(p.parent for p in args.folder.glob("*/expected.json"))
    if not case_dirs:
        sys.exit(f"No test cases found: expected {args.folder}/<case>/expected.json")

    with get_sessionmaker()() as db:
        categories = list(
            db.scalars(
                select(Category).where(Category.is_active).options(selectinload(Category.fields))
            )
        )
    by_code = {category.code: category for category in categories}

    print(f"Vision model : {vision.model}")
    print(f"OCR model    : {ocr.model if ocr else '(none)'}")
    print(f"Cases        : {len(case_dirs)}   timeout {timeout:.0f}s\n")

    scores: dict[str, FieldScore] = defaultdict(FieldScore)
    durations: list[float] = []
    failures: list[str] = []
    category_right = category_total = 0
    low_confidence_and_wrong = wrong_total = 0
    details: list[dict[str, Any]] = []

    for case_dir in case_dirs:
        name = case_dir.name
        expected = json.loads((case_dir / "expected.json").read_text())
        category = by_code.get(str(expected.get("category", "")).upper())
        if category is None and not args.suggest_category:
            failures.append(f"{name}: unknown category {expected.get('category')!r}")
            continue
        try:
            images = load_images(case_dir, settings.ai_max_images)
        except InvalidImage as exc:
            failures.append(f"{name}: {exc}")
            continue
        if not images:
            failures.append(f"{name}: no photos")
            continue

        started = time.monotonic()
        try:
            outcome = run_extraction(
                images=images,
                category=None if args.suggest_category else category,
                all_categories=categories,
                vision=vision,
                ocr=ocr,
                timeout=timeout,
            )
        except (ExtractionFailed, ExtractionTimeout) as exc:
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"  FAILED  {name}")
            continue
        durations.append(time.monotonic() - started)

        if args.suggest_category and category is not None:
            category_total += 1
            category_right += outcome.category_code == category.code

        mistakes = []
        for key, want in expected.get("fields", {}).items():
            got = outcome.fields.get(key)
            score = scores[key]
            if want is None:
                if got is None:
                    score.correct_empty += 1
                    continue
                score.invented += 1
                outcome_name = "invented"
            elif got is None:
                score.missed += 1
                mistakes.append(f"{key}: missed (expected {want!r})")
                continue
            elif values_match(got.value, want):
                score.correct += 1
                score.confidence_when_right.append(got.confidence)
                continue
            else:
                score.wrong += 1
                outcome_name = "wrong"
            score.confidence_when_not.append(got.confidence)
            wrong_total += 1
            low_confidence_and_wrong += got.confidence < threshold
            mistakes.append(
                f"{key}: {outcome_name} - got {got.value!r} ({got.confidence:.2f}), "
                f"expected {want!r}"
            )

        print(f"  {'ok    ' if not mistakes else 'errors'}  {name}  ({durations[-1]:.1f}s)")
        for mistake in mistakes:
            print(f"            {mistake}")
        details.append(
            {
                "case": name,
                "seconds": round(durations[-1], 2),
                "attempts": outcome.attempts,
                "suggested_category": outcome.category_code,
                "fields": {
                    k: {"value": v.value, "confidence": v.confidence}
                    for k, v in outcome.fields.items()
                },
                "expected": expected.get("fields", {}),
                "mistakes": mistakes,
            }
        )

    header = (
        f"{'field':<32}{'cases':>6}{'correct':>8}{'wrong':>6}{'missed':>7}{'invented':>9}"
        f"{'accuracy':>9}{'precision':>10}{'conf ok':>8}{'conf bad':>9}"
    )
    print("\n" + header + "\n" + "-" * len(header))
    for key in sorted(scores):
        s = scores[key]
        print(
            f"{key:<32}{s.total:>6}{s.correct:>8}{s.wrong:>6}{s.missed:>7}{s.invented:>9}"
            f"{percent(s.accuracy):>9}{percent(s.precision):>10}"
            f"{mean(s.confidence_when_right):>8}{mean(s.confidence_when_not):>9}"
        )
    overall = FieldScore()
    for s in scores.values():
        for attribute in ("correct", "wrong", "missed", "invented", "correct_empty"):
            setattr(overall, attribute, getattr(overall, attribute) + getattr(s, attribute))
    print("-" * len(header))
    print(
        f"{'ALL FIELDS':<32}{overall.total:>6}{overall.correct:>8}{overall.wrong:>6}"
        f"{overall.missed:>7}{overall.invented:>9}{percent(overall.accuracy):>9}"
        f"{percent(overall.precision):>10}"
    )

    print(
        "\naccuracy  = right without the user touching it (correct value, or correctly empty)"
        "\nprecision = when the model gave a value, how often it was right"
        "\nconf ok / conf bad = mean confidence on right / wrong-or-invented answers"
    )
    if wrong_total:
        print(
            f"\nOf {wrong_total} wrong or invented values, {low_confidence_and_wrong} were below "
            f"the {threshold} confidence threshold (so would have been highlighted to the user)."
        )
    if category_total:
        print(f"Category suggestion: {category_right}/{category_total} correct")
    if durations:
        ordered = sorted(durations)
        p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
        print(f"Time per item: mean {statistics.fmean(durations):.1f}s, p95 {p95:.1f}s")
    if failures:
        print(f"\n{len(failures)} case(s) could not be scored:")
        for failure in failures:
            print(f"  {failure}")

    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "vision_model": vision.model,
                    "ocr_model": ocr.model if ocr else None,
                    "fields": {
                        key: {
                            "cases": s.total,
                            "correct": s.correct,
                            "wrong": s.wrong,
                            "missed": s.missed,
                            "invented": s.invented,
                            "accuracy": s.accuracy,
                            "precision": s.precision,
                        }
                        for key, s in scores.items()
                    },
                    "cases": details,
                    "failures": failures,
                },
                indent=2,
            )
        )
        print(f"\nFull results written to {args.json}")


if __name__ == "__main__":
    main()
