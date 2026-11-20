"""Measure area-check analysis on a folder of labelled photos, so vision
models on the DGX can be compared.

    make eval-area dir=eval_area
    make eval-area dir=eval_area args="--model other-vlm --base-url http://host.docker.internal:8013/v1"

Folder layout (inside backend/, so the container can see it):

    eval_area/
      ward-01.jpg
      corridor-02.jpg
      labels.json

labels.json - for each photo, the kind of area and what is really wrong in it:

    {
      "ward-01.jpg":     {"area_type": "ward", "issues": ["IPC-03", "SAF-11"]},
      "corridor-02.jpg": {"area_type": "corridor", "issues": []}
    }

`issues` lists the checklist codes a careful person would flag in that photo.
Every other active checklist item for that area type is expected NOT to be
flagged (the model may answer "ok" or "not_visible" - both are right).

Per checklist item the report gives:
  accuracy             share of photos where the model agreed with the label
  false positive rate  of the photos where the item is fine, how often it was flagged
  recall               of the photos where the item is wrong, how often it was caught
and overall: time per photo, and how many photos could not be analysed.

Runs exactly what the worker runs: faces are blurred first, then the same
prompt, validation and retry. Model settings default to .env; the flags
override them. Nothing is written to the database. Photos used here are real
pictures of the hospital: keep the folder out of git (backend/eval_area/ is
ignored) and delete it when done.
"""

import argparse
import io
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from app.ai import VISION_PROVIDERS
from app.ai.area_pipeline import AnalysisFailed, analyse_photo
from app.ai.area_prompt import ChecklistEntry
from app.ai.base import ExtractionTimeout, ProviderError, VisionExtractor
from app.core.config import Settings, get_settings
from app.db.session import get_sessionmaker
from app.models.enums import AreaType
from app.services import area_checks
from app.services.photos import InvalidImage, load_image
from app.vision import privacy

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass
class ItemScore:
    title: str
    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0
    true_negative: int = 0

    @property
    def photos(self) -> int:
        return self.true_positive + self.false_positive + self.false_negative + self.true_negative

    @property
    def accuracy(self) -> float | None:
        return (self.true_positive + self.true_negative) / self.photos if self.photos else None

    @property
    def false_positive_rate(self) -> float | None:
        fine = self.false_positive + self.true_negative
        return self.false_positive / fine if fine else None

    @property
    def recall(self) -> float | None:
        wrong = self.true_positive + self.false_negative
        return self.true_positive / wrong if wrong else None

    def add(self, *, expected: bool, flagged: bool) -> None:
        if expected and flagged:
            self.true_positive += 1
        elif expected:
            self.false_negative += 1
        elif flagged:
            self.false_positive += 1
        else:
            self.true_negative += 1


@dataclass
class Run:
    scores: dict[str, ItemScore] = field(default_factory=dict)
    seconds: list[float] = field(default_factory=list)
    failures: list[tuple[str, str]] = field(default_factory=list)
    retried: int = 0
    photos: list[dict[str, Any]] = field(default_factory=list)


def build_vision(settings: Settings, args: argparse.Namespace) -> VisionExtractor:
    provider = args.provider or settings.ai_vlm_provider
    base_url = args.base_url or settings.ai_vlm_base_url
    model = args.model or settings.ai_vlm_model
    if not (provider and base_url and model):
        sys.exit(
            "No vision model configured. Set AI_VLM_PROVIDER / AI_VLM_BASE_URL / AI_VLM_MODEL "
            "in .env, or pass --provider, --base-url and --model."
        )
    # Re-validates the "local addresses only" rule for a URL given on the command line.
    checked = Settings(ai_vlm_base_url=base_url)
    return VISION_PROVIDERS[provider](
        checked.ai_vlm_base_url, model, settings.ai_vlm_api_key, json_mode=settings.ai_vlm_json_mode
    )


def prepare(path: Path, max_side: int, *, blur: bool) -> bytes:
    """The picture as the worker would send it: faces blurred, no larger than needed."""
    image = load_image(path.read_bytes())
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if blur:
        image = privacy.anonymise(image).image
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


def percent(value: float | None) -> str:
    return "   -" if value is None else f"{value * 100:3.0f}%"


def evaluate(
    folder: Path,
    labels: dict[str, Any],
    checklists: dict[AreaType, list[ChecklistEntry]],
    vision: VisionExtractor,
    *,
    timeout: float,
    max_side: int,
    blur: bool,
) -> Run:
    run = Run()
    for name in sorted(labels):
        label = labels[name]
        path = folder / name
        try:
            area_type = AreaType(label["area_type"])
        except (KeyError, ValueError):
            run.failures.append((name, f"unknown area_type {label.get('area_type')!r}"))
            continue
        items = checklists[area_type]
        expected = {str(code).upper() for code in label.get("issues", [])}
        unknown = expected - {item.code for item in items}
        if unknown:
            run.failures.append(
                (name, f"{', '.join(sorted(unknown))} not in the {area_type.value} checklist")
            )
            continue
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            run.failures.append((name, "file not found"))
            continue
        try:
            image = prepare(path, max_side, blur=blur)
            started = time.monotonic()
            analysis = analyse_photo(
                image=image,
                area_type_label=area_checks.AREA_TYPE_LABELS[area_type],
                items=items,
                vision=vision,
                timeout=timeout,
            )
        except (InvalidImage, privacy.PrivacyError, AnalysisFailed) as exc:
            run.failures.append((name, str(exc)))
            continue
        except (ProviderError, ExtractionTimeout) as exc:
            run.failures.append((name, f"model server: {exc}"))
            continue
        run.seconds.append(time.monotonic() - started)
        run.retried += analysis.attempts - 1
        flagged = {code for code, result in analysis.results.items() if result.status == "issue"}
        for item in items:
            score = run.scores.setdefault(item.code, ItemScore(item.title))
            score.add(expected=item.code in expected, flagged=item.code in flagged)
        run.photos.append(
            {
                "photo": name,
                "area_type": area_type.value,
                "expected": sorted(expected),
                "flagged": sorted(flagged),
                "missed": sorted(expected - flagged),
                "false_positives": sorted(flagged - expected),
                "seconds": round(run.seconds[-1], 2),
                "results": {code: result.as_dict() for code, result in analysis.results.items()},
            }
        )
        sys.stdout.write(
            f"  {name:<32} {run.seconds[-1]:5.1f}s  "
            f"missed: {', '.join(sorted(expected - flagged)) or '-':<20} "
            f"false: {', '.join(sorted(flagged - expected)) or '-'}\n"
        )
    return run


def report(run: Run, model: str) -> str:
    lines = ["", f"Model: {model}", ""]
    header = (
        f"{'Item':<8} {'Photos':>6} {'Wrong':>6} {'Acc':>5} {'FP rate':>8} {'Recall':>7}  Title"
    )
    lines += [header, "-" * len(header)]
    total = ItemScore("all")
    for code in sorted(run.scores):
        score = run.scores[code]
        for name in ("true_positive", "false_positive", "false_negative", "true_negative"):
            setattr(total, name, getattr(total, name) + getattr(score, name))
        wrong = score.true_positive + score.false_negative
        lines.append(
            f"{code:<8} {score.photos:>6} {wrong:>6} {percent(score.accuracy):>5} "
            f"{percent(score.false_positive_rate):>8} {percent(score.recall):>7}  {score.title}"
        )
    lines.append("-" * len(header))
    lines.append(
        f"{'ALL':<8} {total.photos:>6} {total.true_positive + total.false_negative:>6} "
        f"{percent(total.accuracy):>5} {percent(total.false_positive_rate):>8} "
        f"{percent(total.recall):>7}"
    )
    lines.append("")
    if run.seconds:
        lines.append(
            f"Time per photo: mean {statistics.fmean(run.seconds):.1f}s, "
            f"median {statistics.median(run.seconds):.1f}s, slowest {max(run.seconds):.1f}s "
            f"({len(run.seconds)} photos; {run.retried} answers had to be asked for twice)"
        )
        lines.append(
            f"One worker analyses about {3600 / statistics.fmean(run.seconds):.0f} photos an hour."
        )
    if run.failures:
        lines.append(f"Not analysed: {len(run.failures)}")
        lines += [f"  {name}: {why}" for name, why in run.failures]
    lines.append(
        "Wrong = photos where the label says the item is a problem. Recall is only "
        "meaningful for items with several such photos."
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--provider", choices=sorted(VISION_PROVIDERS))
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--no-blur", action="store_true", help="skip face blurring (test images)")
    parser.add_argument("--json", type=Path, help="also write full results to this file")
    args = parser.parse_args()

    settings = get_settings()
    labels_file = args.folder / "labels.json"
    if not labels_file.is_file():
        sys.exit(f"{labels_file} not found. See the top of this script for the format.")
    labels = json.loads(labels_file.read_text())
    vision = build_vision(settings, args)

    with get_sessionmaker()() as db:
        checklists = {
            area_type: [
                ChecklistEntry(item.code, item.title, item.visual_cues)
                for item in area_checks.list_checklist(db, area_type=area_type)
            ]
            for area_type in AreaType
        }
    if not any(checklists.values()):
        sys.exit("The checklist is empty. Run: python -m app.scripts.area_check_defaults")

    sys.stdout.write(f"{len(labels)} labelled photos, model {vision.model}\n")
    run = evaluate(
        args.folder,
        labels,
        checklists,
        vision,
        timeout=args.timeout or settings.area_check_analysis_timeout_seconds,
        max_side=settings.area_check_analysis_max_dimension,
        blur=not args.no_blur,
    )
    sys.stdout.write(report(run, vision.model))
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "model": vision.model,
                    "photos": run.photos,
                    "failures": run.failures,
                    "items": {
                        code: {
                            "title": score.title,
                            "true_positive": score.true_positive,
                            "false_positive": score.false_positive,
                            "false_negative": score.false_negative,
                            "true_negative": score.true_negative,
                            "accuracy": score.accuracy,
                            "false_positive_rate": score.false_positive_rate,
                            "recall": score.recall,
                        }
                        for code, score in sorted(run.scores.items())
                    },
                    "seconds": run.seconds,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
