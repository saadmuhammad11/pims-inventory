"""Area checks, stage 4: the prompt, strict validation of the model's answer,
the job queue, and what a worker does with one job. The model is always a
fake - tests never reach a model server."""

import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.area_parsing import parse_area_reply
from app.ai.area_pipeline import AnalysisFailed, analyse_photo
from app.ai.area_prompt import SYSTEM_PROMPT, ChecklistEntry, build_parts, output_schema
from app.ai.base import ImagePart, ProviderError, TextPart
from app.ai.parsing import MalformedOutput
from app.core.config import get_settings
from app.models import (
    AreaCheckFlag,
    AreaCheckPhoto,
    AreaCheckSubmission,
    ChecklistItem,
    Department,
    Location,
    Notification,
    User,
)
from app.models.enums import (
    AnalysisStatus,
    AreaType,
    FlagDecision,
    NotificationKind,
    Severity,
    SubmissionOutcome,
)
from app.services import area_analysis, area_checks
from app.storage.local import LocalStorage

API = "/api/v1"
BASE = f"{API}/area-checks"
ITEMS = [
    ChecklistEntry("IPC-03", "Overflowing waste bin", "A bin filled above its rim."),
    ChecklistEntry("SAF-06", "Exposed or damaged wiring", "Bare copper or frayed cable."),
]
CODES = [item.code for item in ITEMS]


def answer(**statuses: Any) -> str:
    """A model reply: `IPC_03="issue"` or `IPC_03={"status": ..., ...}`; the rest ok.
    `codes` may repeat or add codes to build a wrong answer."""
    results: dict[str, Any] = {}
    for code in statuses.pop("codes", CODES):
        given = statuses.get(code.replace("-", "_"), "ok")
        entry: dict[str, Any] = {"status": "ok", "confidence": 0.9}
        if isinstance(given, dict):
            entry.update(given)
        else:
            entry["status"] = given
        if entry["status"] == "issue":
            entry.setdefault("seen", "Looks wrong.")
            entry.setdefault("box", [100, 200, 400, 600])
        results[code] = entry
    return json.dumps({"results": results})


class FakeVision:
    model = "fake-vlm"

    def __init__(self, *replies: str | Exception) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def generate(
        self, system: str, parts: list, *, json_schema: dict, timeout: float, **kw: Any
    ) -> str:
        self.calls.append({"system": system, "parts": parts, "schema": json_schema, **kw})
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


# --- the prompt -------------------------------------------------------------------


def test_prompt_carries_only_the_area_type_and_the_checklist() -> None:
    parts = build_parts("Ward", ITEMS, b"jpeg-bytes")
    assert isinstance(parts[0], TextPart) and isinstance(parts[1], ImagePart)
    text = parts[0].text
    assert text.startswith("Area type: Ward")
    assert "- IPC-03 | Overflowing waste bin\n  Look for: A bin filled above its rim." in text
    assert "- SAF-06 | Exposed or damaged wiring" in text
    assert "0-1000" in text
    for rule in ("clearly visible", "Never guess", "not_visible", "any person"):
        assert rule in SYSTEM_PROMPT

    # A whole checklist: only an issue has to say what and where.
    whole = [ChecklistEntry(f"X-{n:02d}", "t", "c") for n in range(5)]
    assert 'For an "issue" also' in build_parts("Ward", whole, b"x")[0].text
    schema = output_schema([item.code for item in whole])["properties"]["results"]
    assert schema["required"] == list(schema["properties"]) == [item.code for item in whole]
    assert schema["additionalProperties"] is False
    fine, issue = schema["properties"]["X-00"]["anyOf"]
    assert fine["properties"]["status"]["enum"] == ["ok", "not_visible"]
    assert fine["required"] == ["status", "confidence"]
    assert issue["properties"]["status"]["enum"] == ["issue"]
    assert issue["required"] == ["status", "confidence", "seen", "box"]
    # One or two items (an "after" photo): every verdict says what was seen.
    assert "For every code also" in text
    few = output_schema(CODES)["properties"]["results"]["properties"]["SAF-06"]["anyOf"][0]
    assert few["required"] == ["status", "confidence", "seen"]


# --- validating the answer --------------------------------------------------------


def test_a_good_answer_is_parsed() -> None:
    results = parse_area_reply(
        answer(IPC_03={"status": "issue", "confidence": 0.82, "seen": "Bin  is\noverflowing."}),
        CODES,
    )
    assert list(results) == CODES
    bin_ = results["IPC-03"]
    assert bin_.status == "issue" and bin_.confidence == 0.82
    assert bin_.seen == "Bin is overflowing."
    # [100, 200, 400, 600] on the 0-1000 grid, as fractions of the picture.
    assert bin_.box.as_dict() == {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
    assert results["SAF-06"].status == "ok" and results["SAF-06"].box is None


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("I think the room looks fine.", "no JSON object"),
        ('{"results": "none"}', "wrong structure"),
        (answer(codes=["IPC-03"]), "no result for SAF-06"),
        (answer(codes=["IPC-03", "SAF-06", "XXX-99"]), "XXX-99 is not a code"),
        (
            '{"results": {"IPC-03": {"status": "ok", "confidence": 0.9}, "ipc-03": '
            '{"status": "ok", "confidence": 0.9}, "SAF-06": {"status": "ok", "confidence": 0.9}}}',
            "more than once",
        ),
        ('{"results": [{"code": "IPC-03", "status": "ok", "confidence": 0.9}]}', "wrong structure"),
        (answer(IPC_03="maybe"), "status must be"),
        (answer(IPC_03={"confidence": 1.7}), "wrong structure"),
        (answer(IPC_03={"status": "issue", "box": [1, 2, 3]}), "needs a box"),
        (answer(IPC_03={"status": "issue", "box": [100, 200, 5000, 600]}), "0-1000 scale"),
        (answer(IPC_03={"status": "issue", "box": [400, 200, 100, 600]}), "box is empty"),
        (answer(IPC_03={"status": "issue", "seen": " "}), "short description"),
    ],
)
def test_a_bad_answer_is_refused_with_a_reason(reply: str, reason: str) -> None:
    with pytest.raises(MalformedOutput, match=reason):
        parse_area_reply(reply, CODES)


def test_a_box_slightly_over_the_edge_is_clipped_not_refused() -> None:
    results = parse_area_reply(answer(IPC_03={"status": "issue", "box": [-5, 0, 1010, 500]}), CODES)
    assert results["IPC-03"].box.as_dict() == {"x": 0, "y": 0, "width": 1, "height": 0.5}


# --- the pipeline -----------------------------------------------------------------


def test_malformed_output_is_retried_once_with_the_reason() -> None:
    vision = FakeVision("not json", answer(SAF_06="issue"))
    analysis = analyse_photo(
        image=b"x", area_type_label="Ward", items=ITEMS, vision=vision, timeout=30
    )
    assert analysis.attempts == 2 and analysis.results["SAF-06"].status == "issue"
    retry_text = vision.calls[1]["parts"][-1].text
    assert "could not be used" in retry_text and "no JSON object" in retry_text
    # Room for a whole checklist in the answer.
    assert vision.calls[0]["max_output_tokens"] >= 300


def test_two_malformed_answers_fail() -> None:
    vision = FakeVision("nope")
    with pytest.raises(AnalysisFailed, match="not valid after a retry"):
        analyse_photo(image=b"x", area_type_label="Ward", items=ITEMS, vision=vision, timeout=30)
    assert len(vision.calls) == 2


# --- the queue and the worker -----------------------------------------------------


@pytest.fixture
def ward(db: Session, department: Department) -> Location:
    area_checks.ensure_defaults(db)
    place = Location(department_id=department.id, block="A", floor="1", area_type=AreaType.WARD)
    db.add(place)
    db.commit()
    return place


def make_submission(
    db: Session, storage: LocalStorage, user: User, location: Location, photos: int = 1
) -> AreaCheckSubmission:
    submission = AreaCheckSubmission(
        user_id=user.id, location_id=location.id, area_type=location.area_type
    )
    db.add(submission)
    db.flush()
    for index in range(photos):
        buffer = io.BytesIO()
        Image.new("RGB", (640, 480), (index * 40, 90, 120)).save(buffer, format="JPEG")
        key = f"area-checks/t/{submission.id}-{index}.jpg"
        storage.save(key, io.BytesIO(buffer.getvalue()))
        db.add(
            AreaCheckPhoto(
                submission_id=submission.id,
                uploaded_by_id=user.id,
                storage_key=key,
                thumbnail_key=key,
                width=640,
                height=480,
                size_bytes=len(buffer.getvalue()),
                phash=f"{submission.id:08x}{index:08x}",
                faces_blurred=0,
            )
        )
    db.commit()
    db.refresh(submission)
    return submission


def ward_answer(db: Session, **statuses: Any) -> str:
    codes = [item.code for item in area_checks.list_checklist(db, area_type=AreaType.WARD)]
    return answer(codes=codes, **statuses)


def flags_of(db: Session, submission: AreaCheckSubmission) -> list[AreaCheckFlag]:
    return list(
        db.scalars(
            select(AreaCheckFlag)
            .where(AreaCheckFlag.submission_id == submission.id)
            .order_by(AreaCheckFlag.id)
        )
    )


def test_jobs_are_claimed_oldest_first_and_only_once(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    first = make_submission(db, storage, staff, ward)
    second = make_submission(db, storage, staff, ward)
    first.created_at = datetime.now(UTC) - timedelta(minutes=5)
    db.commit()

    assert area_analysis.claim_next(db) == first.id
    assert area_analysis.claim_next(db) == second.id
    assert area_analysis.claim_next(db) is None
    db.refresh(first)
    assert first.analysis_status == AnalysisStatus.RUNNING and first.attempts == 1

    # A worker that died: its job is handed out again once the lease is old.
    first.locked_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert area_analysis.claim_next(db) == first.id
    db.refresh(first)
    assert first.attempts == 2


def test_a_job_whose_worker_keeps_dying_is_given_up(
    db: Session, storage: LocalStorage, staff: User, ward: Location, monkeypatch
) -> None:
    """A photo that kills the worker (out of memory) never reaches `process`'s
    error handling. Without a cap it would be reclaimed - and kill the worker
    again - every lease, for ever."""
    monkeypatch.setattr(get_settings(), "area_check_job_max_attempts", 2)
    job = make_submission(db, storage, staff, ward)
    for _ in range(2):
        assert area_analysis.claim_next(db) == job.id
        job.locked_at = datetime.now(UTC) - timedelta(hours=1)  # the worker died
        db.commit()
    assert area_analysis.claim_next(db) is None
    db.refresh(job)
    assert job.analysis_status == AnalysisStatus.FAILED and "several times" in job.error


def test_a_worker_that_lost_its_claim_does_not_undo_the_other_workers_result(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward)
    job = area_analysis.claim_next(db)
    db.refresh(submission)
    stale_claim = submission.locked_at
    # The lease ran out; a second worker claimed the job and finished it.
    submission.locked_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert area_analysis.claim_next(db) == job
    assert area_analysis.process(db, storage, job, FakeVision(ward_answer(db))) == (
        AnalysisStatus.COMPLETED
    )
    # The first worker now times out / fails, late.
    area_analysis._fail(db, job, "too late", stale_claim)
    area_analysis._put_back(db, job, "too late", stale_claim)
    db.refresh(submission)
    assert submission.analysis_status == AnalysisStatus.COMPLETED and submission.error is None


def test_a_clean_photo_completes_with_no_flags(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward)
    vision = FakeVision(ward_answer(db))
    job = area_analysis.claim_next(db)
    assert area_analysis.process(db, storage, job, vision) == AnalysisStatus.COMPLETED

    db.refresh(submission)
    assert submission.outcome == SubmissionOutcome.NO_ISSUES
    assert submission.model == "fake-vlm" and submission.duration_ms is not None
    assert submission.analysed_at is not None and submission.locked_at is None
    assert flags_of(db, submission) == []
    # The verdict on every item is kept with the photo.
    results = submission.photos[0].results
    assert results["IPC-01"] == {
        "status": "ok",
        "confidence": 0.9,
        "seen": "",
        "box": None,
    }

    # The prompt was built for a ward: ward items only.
    text = vision.calls[0]["parts"][0].text
    assert text.startswith("Area type: Ward")
    assert "IPC-07" in text and "IPC-13" not in text  # washroom-only item left out
    assert db.scalars(select(Notification)).all() == []


def test_the_photos_of_one_check_are_analysed_side_by_side(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    """Four photos, each taking a moment: together, not one after another -
    and every photo still gets its own verdicts."""
    import threading
    import time

    submission = make_submission(db, storage, staff, ward, photos=4)
    reply = ward_answer(db)
    together = {"now": 0, "most": 0}
    lock = threading.Lock()

    class SlowVision(FakeVision):
        def generate(self, *args: Any, **kwargs: Any) -> str:
            with lock:
                together["now"] += 1
                together["most"] = max(together["most"], together["now"])
            time.sleep(0.3)
            with lock:
                together["now"] -= 1
            return reply

    vision = SlowVision(reply)
    job = area_analysis.claim_next(db)
    started = time.monotonic()
    assert area_analysis.process(db, storage, job, vision) == AnalysisStatus.COMPLETED
    assert time.monotonic() - started < 0.9  # four in a row would be 1.2 s
    assert together["most"] >= 2
    db.refresh(submission)
    assert all(photo.results and "IPC-01" in photo.results for photo in submission.photos)


def test_flags_low_confidence_and_critical_notification(
    db: Session, storage: LocalStorage, staff: User, admin: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward, photos=2)
    vision = FakeVision(
        ward_answer(
            db,
            IPC_02={"status": "issue", "confidence": 0.93, "seen": "Red pool on the floor."},
            IPC_03={"status": "issue", "confidence": 0.41, "seen": "Bin may be full."},
            SAF_10="not_visible",
        ),
        ward_answer(db),
    )
    area_analysis.process(db, storage, area_analysis.claim_next(db), vision)

    db.refresh(submission)
    assert submission.outcome == SubmissionOutcome.FLAGGED
    flags = {flag.checklist_item.code: flag for flag in flags_of(db, submission)}
    assert set(flags) == {"IPC-02", "IPC-03"}
    spill = flags["IPC-02"]
    assert spill.severity == Severity.CRITICAL and spill.low_confidence is False
    assert spill.description == "Red pool on the floor."
    assert spill.box == {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
    assert spill.photo_id == submission.photos[0].id
    assert spill.location_id == ward.id and spill.department_id == ward.department_id
    assert spill.decision == FlagDecision.PENDING and spill.model == "fake-vlm"
    # Below the threshold (0.6): kept for review, marked - not dropped.
    assert flags["IPC-03"].low_confidence is True and flags["IPC-03"].severity == Severity.MEDIUM

    # Every administrator is told at once - with a count, and nothing else.
    notes = db.scalars(select(Notification)).all()
    assert [n.user_id for n in notes] == [admin.id]
    assert notes[0].kind == NotificationKind.AREA_ISSUE
    assert notes[0].title == "Critical area check flag"
    assert notes[0].body == "1 critical issue flagged in an area check. Review needed."
    assert notes[0].url == "/area-checks/review"
    assert "floor" not in notes[0].body and "Block" not in notes[0].body


def test_an_unusable_answer_fails_the_job_and_an_admin_can_run_it_again(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    ward: Location,
    admin_headers: dict,
    staff_headers: dict,
) -> None:
    submission = make_submission(db, storage, staff, ward)
    job = area_analysis.claim_next(db)
    assert area_analysis.process(db, storage, job, FakeVision("garbage")) == AnalysisStatus.FAILED
    db.refresh(submission)
    assert submission.analysis_status == AnalysisStatus.FAILED
    assert "not valid after a retry" in submission.error
    assert flags_of(db, submission) == [] and submission.photos[0].results is None
    assert area_analysis.claim_next(db) is None  # not retried on its own

    summary = client.get(f"{BASE}/review/summary", headers=admin_headers).json()
    assert summary["queue"]["failed"] == 1 and summary["queue"]["queued"] == 0
    listed = client.get(f"{BASE}/submissions", headers=admin_headers).json()
    assert [s["id"] for s in listed] == [submission.id]

    url = f"{BASE}/submissions/{submission.id}/reanalyse"
    assert client.post(url, headers=staff_headers).status_code == 403
    again = client.post(url, headers=admin_headers)
    assert again.status_code == 200 and again.json()["analysis_status"] == "queued"
    assert client.post(url, headers=admin_headers).status_code == 409  # only a failed one
    assert (
        client.post(f"{BASE}/submissions/999999/reanalyse", headers=admin_headers).status_code
        == 404
    )

    job = area_analysis.claim_next(db)
    area_analysis.process(db, storage, job, FakeVision(ward_answer(db)))
    db.refresh(submission)
    assert submission.analysis_status == AnalysisStatus.COMPLETED and submission.error is None


def test_a_model_server_that_is_down_puts_the_job_back_then_gives_up(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward)
    down = FakeVision(ProviderError("connection refused"))
    job = area_analysis.claim_next(db)
    assert area_analysis.process(db, storage, job, down) == AnalysisStatus.QUEUED
    db.refresh(submission)
    assert submission.analysis_status == AnalysisStatus.QUEUED and submission.attempts == 1
    # Not straight away: a minute later.
    assert area_analysis.claim_next(db) is None
    later = datetime.now(UTC) + timedelta(minutes=2)
    assert area_analysis.claim_next(db, later) == submission.id

    for _ in range(10):
        area_analysis.process(db, storage, submission.id, down)
        db.refresh(submission)
        if submission.analysis_status == AnalysisStatus.FAILED:
            break
        submission.locked_at = None
        db.commit()
        area_analysis.claim_next(db)
    assert submission.analysis_status == AnalysisStatus.FAILED
    assert "could not be reached" in submission.error and submission.attempts == 5


def test_no_model_configured_fails_with_an_explanation(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward)
    area_analysis.process(db, storage, area_analysis.claim_next(db), None)
    db.refresh(submission)
    assert submission.analysis_status == AnalysisStatus.FAILED and "AI_VLM" in submission.error


def test_a_deactivated_item_is_not_asked_about(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    db.scalar(select(ChecklistItem).where(ChecklistItem.code == "IPC-01")).is_active = False
    db.commit()
    make_submission(db, storage, staff, ward)
    vision = FakeVision(ward_answer(db))
    area_analysis.process(db, storage, area_analysis.claim_next(db), vision)
    assert "IPC-01" not in vision.calls[0]["parts"][0].text


def test_queue_figures_are_for_reviewers(
    client: TestClient,
    db: Session,
    storage: LocalStorage,
    staff: User,
    ward: Location,
    admin_headers: dict,
    staff_headers: dict,
) -> None:
    make_submission(db, storage, staff, ward)
    done = make_submission(db, storage, staff, ward)
    area_analysis.claim_next(db)
    queue = client.get(f"{BASE}/review/summary", headers=admin_headers).json()["queue"]
    assert queue["queued"] == 1 and queue["running"] == 1 and queue["oldest_queued_at"]
    assert queue["workers"] == 8 and "ai_enabled" in queue and "model" in queue

    area_analysis.process(db, storage, done.id, FakeVision(ward_answer(db)))
    assert client.get(f"{BASE}/review/summary", headers=staff_headers).status_code == 403
    assert client.get(f"{BASE}/submissions", headers=staff_headers).status_code == 403
    assert client.get(f"{BASE}/review/summary").status_code == 401


# --- one job, written once ----------------------------------------------------------


def test_a_job_another_worker_has_since_claimed_writes_nothing(
    db: Session, storage: LocalStorage, staff: User, ward: Location
) -> None:
    submission = make_submission(db, storage, staff, ward)
    job = area_analysis.claim_next(db)

    class SlowVision(FakeVision):
        """While the model is thinking, the lease runs out and the job is
        claimed again (a new `locked_at`)."""

        def generate(self, *args: Any, **kw: Any) -> str:
            db.execute(
                update(AreaCheckSubmission)
                .where(AreaCheckSubmission.id == job)
                .values(locked_at=datetime.now(UTC) + timedelta(minutes=1))
            )
            return super().generate(*args, **kw)

    vision = SlowVision(ward_answer(db, SAF_06="issue"))
    assert area_analysis.process(db, storage, job, vision) is None
    db.refresh(submission)
    # Still the other worker's job, and nothing of ours was kept.
    assert submission.analysis_status == AnalysisStatus.RUNNING
    assert flags_of(db, submission) == [] and submission.photos[0].results is None


def test_results_that_are_already_there_are_not_written_twice(
    db: Session, storage: LocalStorage, staff: User, ward: Location, department: Department
) -> None:
    submission = make_submission(db, storage, staff, ward)
    job = area_analysis.claim_next(db)
    item = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "SAF-06"))
    # The other run of this job got its flag in first.
    db.add(
        AreaCheckFlag(
            submission_id=submission.id,
            photo_id=submission.photos[0].id,
            checklist_item_id=item.id,
            location_id=ward.id,
            department_id=department.id,
            severity=Severity.CRITICAL,
            confidence=0.9,
            description="Bare wires.",
            box={"x": 0.1, "y": 0.1, "width": 0.2, "height": 0.2},
        )
    )
    db.commit()

    vision = FakeVision(ward_answer(db, SAF_06="issue"))
    # Not a crash, not "failed" and not a second flag: the flag that is there
    # stays as it is (a check analysed again after its location was corrected
    # goes the same way), and the run completes.
    assert area_analysis.process(db, storage, job, vision) == AnalysisStatus.COMPLETED
    db.expire_all()
    assert [flag.description for flag in flags_of(db, submission)] == ["Bare wires."]
    assert db.get(AreaCheckSubmission, submission.id).outcome == "flagged"
