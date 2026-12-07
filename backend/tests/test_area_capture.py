"""Area checks, stage 2: blurring faces before a photo is kept, refusing the
same picture twice, and submitting a check."""

import base64
import io
import os
import random
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints import area_capture as area_capture_endpoint
from app.models import (
    AreaCheckAssignment,
    AreaCheckPhoto,
    AreaCheckRound,
    AreaCheckShift,
    AreaCheckSubmission,
    AuditLog,
    Department,
    Location,
    User,
)
from app.models.enums import AreaType, AssignmentStatus, AuditAction, Role
from app.services import area_capture
from app.storage import get_storage
from app.storage.local import LocalStorage
from app.vision import privacy
from tests.conftest import auth_headers, make_user

API = "/api/v1"
BASE = f"{API}/area-checks"
PORTRAIT = Path(__file__).parent / "data" / "astronaut.png"  # NASA, public domain
FACE_BOX = (170, 40, 300, 200)  # where the face is in that picture


def jpeg(image: Image.Image, quality: int = 90) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def scene(seed: int) -> Image.Image:
    """A picture with no face in it, different for every seed."""
    rng = random.Random(seed)
    image = Image.new("RGB", (800, 600), (rng.randrange(256), rng.randrange(256), 120))
    draw = ImageDraw.Draw(image)
    for _ in range(25):
        x, y = rng.randrange(800), rng.randrange(600)
        colour = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        draw.rectangle((x, y, x + rng.randrange(40, 300), y + rng.randrange(40, 300)), fill=colour)
    return image


def difference(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int]) -> float:
    """Mean absolute pixel difference inside a box."""
    left, right = a.crop(box).convert("L"), b.crop(box).convert("L")
    pairs = zip(left.getdata(), right.getdata(), strict=True)
    return sum(abs(p - q) for p, q in pairs) / (left.width * left.height)


def confident_faces(image: Image.Image) -> list:
    """Faces an ordinary detector is sure of. (`find_faces` is deliberately
    jumpy - it also fires on things that are not faces - so it cannot be used
    to say that a stored picture is clean.)"""
    import cv2
    import numpy as np

    return privacy._yunet(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR), 0.6)


@pytest.fixture
def location(db: Session, department: Department) -> Location:
    place = Location(
        department_id=department.id, block="A", floor="1", room="Ward 3", area_type=AreaType.WARD
    )
    db.add(place)
    db.commit()
    return place


def upload(client: TestClient, headers: dict, image: Image.Image | bytes):
    data = image if isinstance(image, bytes) else jpeg(image)
    return client.post(
        f"{BASE}/photos", content=data, headers={**headers, "Content-Type": "image/jpeg"}
    )


def submit(client: TestClient, headers: dict, location: Location, *photo_ids: int):
    return client.post(
        f"{BASE}/submissions",
        json={"location_id": location.id, "photo_ids": list(photo_ids)},
        headers=headers,
    )


# --- blurring ---------------------------------------------------------------------


def test_a_face_is_found_and_blurred_beyond_recognition() -> None:
    portrait = Image.open(PORTRAIT).convert("RGB")
    assert privacy.find_faces(portrait), "the detector must find the face in the test picture"

    safe = privacy.anonymise(portrait)
    assert safe.faces >= 1
    assert safe.image.size == portrait.size
    # The face is changed out of recognition; the far corner is left alone.
    assert difference(portrait, safe.image, FACE_BOX) > 15
    assert difference(portrait, safe.image, (0, 400, 100, 500)) < 1
    # ... and no detector finds a face in what is kept.
    assert privacy.find_faces(safe.image) == []
    # One person, however many times the passes found them.
    assert safe.faces == 1


def test_small_faces_in_a_wide_shot_are_blurred() -> None:
    portrait = Image.open(PORTRAIT).convert("RGB")
    face = portrait.crop((130, 0, 340, 240))
    room = scene(1).resize((1600, 1200))
    spots = []
    for index, width in enumerate((36, 48, 64, 90)):
        small = face.resize(
            (width, round(width * face.height / face.width)), Image.Resampling.LANCZOS
        )
        spot = (150 + index * 380, 200 + index * 220)
        room.paste(small, spot)
        spots.append((*spot, spot[0] + small.width, spot[1] + small.height))

    safe = privacy.anonymise(room)
    assert safe.faces == len(spots)
    for box in spots:
        assert difference(room, safe.image, box) > 8, f"the face at {box} was left as it was"


def test_a_face_on_its_side_is_blurred() -> None:
    """Someone lying in bed: the face detector only knows upright faces, so
    the picture is also searched turned each way."""
    portrait = Image.open(PORTRAIT).convert("RGB")
    for turn in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180):
        turned = portrait.transpose(turn)
        safe = privacy.anonymise(turned)
        blurred = safe.image.transpose(
            {
                Image.Transpose.ROTATE_90: Image.Transpose.ROTATE_270,
                Image.Transpose.ROTATE_270: Image.Transpose.ROTATE_90,
                Image.Transpose.ROTATE_180: Image.Transpose.ROTATE_180,
            }[turn]
        )
        assert difference(portrait, blurred, FACE_BOX) > 15, f"face left visible when {turn.name}"


def test_a_head_is_blurred_even_when_no_face_can_be_found() -> None:
    """A mask and cap, or a head turned away, leaves the face detector with
    nothing - the person detector still knows where the head is."""
    portrait = Image.open(PORTRAIT).convert("RGB")
    covered = portrait.copy()
    # Paint the face over (as a mask and visor would), leaving hair and ears.
    ImageDraw.Draw(covered).ellipse((185, 70, 285, 195), fill=(200, 215, 225))
    assert privacy._whole_image_faces(_bgr(covered)) == [], "the test needs a face nobody finds"
    safe = privacy.anonymise(covered)
    assert safe.faces >= 1
    # The hair and ears around the painted patch are gone too.
    assert difference(covered, safe.image, (170, 20, 300, 70)) > 8


def test_head_zones_and_rotation_geometry() -> None:
    import cv2

    # Standing: a strip at the top. Lying: both ends.
    assert privacy._head_zones((100, 50, 60, 300)) == [(100, 50, 60, 60)]
    assert privacy._head_zones((0, 0, 300, 80)) == [(0, 0, 90, 80), (210, 0, 90, 80)]
    # A box found in a rotated copy lands where it was in the original.
    width, height = 400, 300
    box = (40, 30, 50, 80)  # in the original
    canvas = np.zeros((height, width), dtype=np.uint8)
    canvas[30:110, 40:90] = 255
    for rotation in privacy.ROTATIONS:
        ys, xs = np.nonzero(cv2.rotate(canvas, rotation))
        seen = (int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1)
        assert privacy._unrotated(seen, rotation, width, height) == box


def _bgr(image: Image.Image) -> "np.ndarray":
    import cv2

    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)


def test_a_picture_without_faces_is_left_alone() -> None:
    room = scene(2)
    safe = privacy.anonymise(room)
    assert safe.faces == 0
    assert difference(room, safe.image, (0, 0, 800, 600)) == 0


def test_text_blur_is_optional_and_hides_text() -> None:
    page = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(page)
    for line in range(6):
        draw.text((60, 60 + line * 80), "PATIENT NAME 0123456789", fill="black", font_size=48)
    assert privacy.anonymise(page).text_regions == 0
    safe = privacy.anonymise(page, blur_text=True)
    assert safe.text_regions >= 3
    assert difference(page, safe.image, (60, 60, 700, 110)) > 5


def test_anything_going_wrong_refuses_the_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> list:
        raise RuntimeError("detector exploded")

    monkeypatch.setattr(privacy, "_yunet", broken)
    with pytest.raises(privacy.PrivacyError):
        privacy.anonymise(scene(3))
    with pytest.raises(privacy.PrivacyError):
        privacy.anonymise(Image.new("RGB", (20, 20)))


def test_picture_hash_survives_recompression_and_tells_pictures_apart() -> None:
    first, second = scene(4), scene(5)
    again = Image.open(io.BytesIO(jpeg(first.resize((640, 480)), quality=60)))
    assert privacy.hash_distance(privacy.dhash(first), privacy.dhash(again)) <= 2
    assert privacy.hash_distance(privacy.dhash(first), privacy.dhash(second)) > 2


# --- uploading --------------------------------------------------------------------


def test_upload_stores_only_the_blurred_photo(
    client: TestClient, staff_headers: dict, storage: LocalStorage, db: Session
) -> None:
    portrait = Image.open(PORTRAIT).convert("RGB")
    response = upload(client, staff_headers, portrait)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["faces_blurred"] >= 1 and body["purged_at"] is None

    photo = db.get(AreaCheckPhoto, body["id"])
    for key in (photo.storage_key, photo.thumbnail_key):
        with storage.open(key) as file:
            kept = Image.open(io.BytesIO(file.read())).convert("RGB")
        assert confident_faces(kept) == [], f"a face can still be found in {key}"
        # ... and it is not the picture that was sent.
        scale = kept.width / portrait.width
        box = tuple(round(value * scale) for value in FACE_BOX)
        assert difference(portrait.resize(kept.size), kept, box) > 15
    # Nothing else was written: two files, both blurred.
    files = [p for p in storage._root.rglob("*") if p.is_file()]
    assert len(files) == 2

    fetched = client.get(f"{BASE}/photos/{photo.id}", headers=staff_headers)
    assert fetched.status_code == 200 and fetched.headers["content-type"] == "image/jpeg"
    assert fetched.headers["cache-control"] == "no-store"
    thumb = client.get(f"{BASE}/photos/{photo.id}/thumbnail", headers=staff_headers)
    assert thumb.status_code == 200


_written: list[str] | None = None  # filled while the test below is watching


def _watch_writes(event: str, args: tuple) -> None:
    """A Python audit hook: every file opened for writing, anywhere."""
    if _written is None or event != "open":
        return
    path, mode, flags = args[0], args[1], args[2]
    writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
        isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
    )
    if writing and isinstance(path, str | bytes | os.PathLike):
        _written.append(os.fsdecode(path))


sys.addaudithook(_watch_writes)


def test_the_picture_as_taken_reaches_no_file_and_no_log(
    client: TestClient,
    staff_headers: dict,
    storage: LocalStorage,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Every file opened for writing while a photo is uploaded is one of the
    two blurred files in storage - no temp file, no spool, nothing else - and
    no log line holds any of the picture. Covers a stored upload and both
    refusals (a duplicate; a picture that could not be checked)."""
    global _written
    sent = jpeg(Image.open(PORTRAIT).convert("RGB"), quality=92)
    temp_before = set(os.listdir(tempfile.gettempdir()))
    caplog.set_level("DEBUG")
    _written = []
    try:
        stored = upload(client, staff_headers, sent)
        duplicate = upload(client, staff_headers, sent)
    finally:
        written, _written = _written, None
    assert stored.status_code == 201 and duplicate.status_code == 409

    root = str(storage._root.resolve())
    outside = [path for path in written if not str(Path(path).resolve()).startswith(root)]
    assert outside == [], f"written outside photo storage: {outside}"
    assert set(os.listdir(tempfile.gettempdir())) == temp_before
    files = [p for p in storage._root.rglob("*") if p.is_file()]
    assert len(files) == 2
    for file in files:
        kept = file.read_bytes()
        assert sent[2000:2064] not in kept  # not the bytes that were sent
        assert confident_faces(Image.open(io.BytesIO(kept)).convert("RGB")) == []

    output = capsys.readouterr()
    logged = output.out + output.err + caplog.text
    # No image bytes in any form a log could carry them.
    for form in (sent[2000:2032].hex(), repr(sent[2000:2032])[2:-1], "\\xff\\xd8"):
        assert form not in logged
    assert base64.b64encode(sent[1800:1890]).decode() not in logged


def test_faces_are_blurred_before_any_write_and_the_queue_sees_only_the_blurred_copy(
    client: TestClient,
    staff_headers: dict,
    storage: LocalStorage,
    db: Session,
    department: Department,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The whole path of a photo with a face, end to end:

    1. at the moment each file is written, its bytes already hold no face
       (the blur comes first - not "written, then blurred");
    2. no database row holds image bytes (only keys and a 64-bit hash);
    3. what the analysis queue hands the vision model is the stored, blurred
       copy - read back from storage, never the original.
    (No temp file, spool or log: `test_the_picture_as_taken_reaches_no_file_and_no_log`.)"""
    from app.ai.base import ImagePart
    from app.services import area_analysis, area_checks
    from tests.test_area_analysis import FakeVision, ward_answer

    area_checks.ensure_defaults(db)
    ward = Location(department_id=department.id, block="B", floor="2", area_type=AreaType.WARD)
    db.add(ward)
    db.commit()

    written: list[tuple[str, bytes]] = []
    real_save = storage.save

    def watching_save(key: str, stream) -> None:
        data = stream.read()
        written.append((key, data))
        real_save(key, io.BytesIO(data))

    monkeypatch.setattr(storage, "save", watching_save)
    sent = jpeg(Image.open(PORTRAIT).convert("RGB"), quality=92)
    assert confident_faces(Image.open(io.BytesIO(sent)).convert("RGB")) != []  # it has a face

    uploaded = upload(client, staff_headers, sent)
    assert uploaded.status_code == 201, uploaded.text
    assert len(written) == 2  # the photo and its thumbnail, nothing else
    for key, data in written:
        assert data != sent and sent[2000:2064] not in data
        assert confident_faces(Image.open(io.BytesIO(data)).convert("RGB")) == [], key

    # 2. No image in the database: every column of the photo row is small.
    photo = db.get(AreaCheckPhoto, uploaded.json()["id"])
    for column in AreaCheckPhoto.__table__.columns:
        value = getattr(photo, column.key)
        assert not isinstance(value, bytes | bytearray), column.key
        assert len(str(value)) < 300, column.key

    # 3. The queue: claim the check like the worker does and see what the
    #    model is given.
    assert submit(client, staff_headers, ward, photo.id).status_code == 201
    vision = FakeVision(ward_answer(db))
    job = area_analysis.claim_next(db)
    assert job is not None
    area_analysis.process(db, storage, job, vision)
    images = [
        part.data for call in vision.calls for part in call["parts"] if isinstance(part, ImagePart)
    ]
    assert images, "the model was given no picture"
    for data in images:
        assert sent[2000:2064] not in data
        assert confident_faces(Image.open(io.BytesIO(data)).convert("RGB")) == []


def test_no_database_connection_is_held_while_faces_are_blurred(
    client: TestClient, staff_headers: dict, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At a shift change hundreds of photos arrive together and each takes
    seconds to blur. If each kept its database connection meanwhile, the pool
    would run dry (it did: HTTP 500s in the load test)."""
    seen: list[bool] = []
    real = area_capture.prepare_photo

    def watched(*args: object, **kwargs: object) -> area_capture.PreparedPhoto:
        seen.append(db.in_transaction())
        return real(*args, **kwargs)

    monkeypatch.setattr(area_capture, "prepare_photo", watched)
    assert upload(client, staff_headers, scene(31)).status_code == 201
    assert seen == [False], "the upload still held a transaction open while blurring"


def test_no_database_connection_is_held_while_the_photo_arrives(
    client: TestClient, staff_headers: dict, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow phone sends its photo for up to RECEIVE_SECONDS, and more uploads
    may wait at once than the pool has connections. Loading the user opened a
    transaction; it must be closed before the body is read."""
    seen: list[bool] = []
    real = area_capture_endpoint._read_body

    async def watched(request: object) -> bytes:
        seen.append(db.in_transaction())
        return await real(request)  # type: ignore[arg-type]

    monkeypatch.setattr(area_capture_endpoint, "_read_body", watched)
    assert upload(client, staff_headers, scene(32)).status_code == 201
    assert seen == [False], "the upload held a transaction open while receiving the photo"


def test_upload_is_refused_when_faces_cannot_be_checked(
    client: TestClient, staff_headers: dict, storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> list:
        raise RuntimeError("detector exploded")

    monkeypatch.setattr(privacy, "_yunet", broken)
    response = upload(client, staff_headers, scene(6))
    assert response.status_code == 422
    assert "faces" in response.json()["detail"][0]["msg"]
    assert [p for p in storage._root.rglob("*") if p.is_file()] == []


def test_upload_validation(client: TestClient, staff_headers: dict) -> None:
    assert upload(client, staff_headers, b"not an image at all").status_code == 422
    assert upload(client, staff_headers, b"").status_code == 400
    assert client.post(f"{BASE}/photos", content=jpeg(scene(7))).status_code == 401


def test_the_same_picture_with_a_face_in_it_is_still_recognised(
    client: TestClient, staff_headers: dict
) -> None:
    """The blur can fall a little differently each time; the duplicate check
    must not depend on it."""
    portrait = Image.open(PORTRAIT).convert("RGB")
    assert upload(client, staff_headers, portrait.resize((1400, 1400))).status_code == 201
    again = upload(client, staff_headers, jpeg(portrait.resize((900, 900)), quality=70))
    assert again.status_code == 409


def test_the_same_picture_twice_is_refused(
    client: TestClient, staff_headers: dict, db: Session, admin: User
) -> None:
    picture = scene(8)
    assert upload(client, staff_headers, picture).status_code == 201
    again = upload(client, staff_headers, jpeg(picture.resize((640, 480)), quality=70))
    assert again.status_code == 409 and "same picture" in again.json()["detail"]
    # A different picture is fine, and so is the same one from someone else.
    assert upload(client, staff_headers, scene(9)).status_code == 201
    other = make_user(db, "other-staff", Role.STAFF)
    assert upload(client, auth_headers(client, other), picture).status_code == 201


def test_who_may_see_a_photo(
    client: TestClient, staff_headers: dict, admin_headers: dict, admin: User, db: Session
) -> None:
    photo_id = upload(client, staff_headers, scene(10)).json()["id"]
    stranger = auth_headers(client, make_user(db, "stranger", Role.STAFF))
    assert client.get(f"{BASE}/photos/{photo_id}", headers=stranger).status_code == 404
    assert client.get(f"{BASE}/photos/{photo_id}/thumbnail", headers=stranger).status_code == 404
    assert client.get(f"{BASE}/photos/999999", headers=staff_headers).status_code == 404

    def views() -> int:
        return len(
            db.scalars(
                select(AuditLog).where(
                    AuditLog.action == AuditAction.PHOTO_VIEW, AuditLog.entity_id == photo_id
                )
            ).all()
        )

    # The owner looking at their own photo is not logged ...
    assert client.get(f"{BASE}/photos/{photo_id}", headers=staff_headers).status_code == 200
    assert views() == 0
    # ... an administrator opening it is, with who they are.
    assert client.get(f"{BASE}/photos/{photo_id}", headers=admin_headers).status_code == 200
    assert views() == 1
    entry = db.scalar(select(AuditLog).where(AuditLog.action == AuditAction.PHOTO_VIEW))
    assert entry.user_id == admin.id and entry.entity_type == "area_check_photos"

    log = client.get(f"{API}/audit-log?action=photo_view", headers=admin_headers).json()
    assert log["items"][0]["summary"] == f"Viewed area-check photo #{photo_id}"


# --- submitting -------------------------------------------------------------------


def test_submit_a_check(
    client: TestClient, staff: User, staff_headers: dict, location: Location
) -> None:
    ids = [upload(client, staff_headers, scene(11)).json()["id"]]
    response = submit(client, staff_headers, location, *ids)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["analysis_status"] == "queued" and body["outcome"] is None
    assert body["area_type"] == "ward" and body["round_id"] is None
    assert body["location"]["id"] == location.id
    assert body["user"] == {"id": staff.id, "full_name": staff.full_name}
    assert [p["id"] for p in body["photos"]] == ids

    mine = client.get(f"{BASE}/my/submissions", headers=staff_headers).json()
    assert mine["total"] == 1 and mine["items"][0]["id"] == body["id"]
    one = client.get(f"{BASE}/submissions/{body['id']}", headers=staff_headers)
    assert one.status_code == 200


def test_submission_rules(
    client: TestClient, staff_headers: dict, location: Location, db: Session
) -> None:
    first = upload(client, staff_headers, scene(13)).json()["id"]
    assert submit(client, staff_headers, location, first).status_code == 201

    # A photo counts once.
    reused = submit(client, staff_headers, location, first)
    assert reused.status_code == 422 and "already submitted" in reused.json()["detail"][0]["msg"]
    # Someone else's photo is as good as missing.
    other = auth_headers(client, make_user(db, "colleague", Role.STAFF))
    theirs = upload(client, other, scene(14)).json()["id"]
    assert submit(client, staff_headers, location, theirs).status_code == 422
    # Exactly one photo, and a real location.
    many = [upload(client, staff_headers, scene(seed)).json()["id"] for seed in range(20, 22)]
    two = submit(client, staff_headers, location, *many)
    assert two.status_code == 422 and "exactly one photo" in two.json()["detail"][0]["msg"]
    assert submit(client, staff_headers, location).status_code == 422
    missing = client.post(
        f"{BASE}/submissions",
        json={"location_id": 999999, "photo_ids": many[:1]},
        headers=staff_headers,
    )
    assert missing.status_code == 422

    # A photo has to be current: an old one cannot be submitted later.
    old = db.get(AreaCheckPhoto, many[0])
    old.created_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()
    stale = submit(client, staff_headers, location, many[0])
    assert stale.status_code == 422 and "Take it again" in stale.json()["detail"][0]["msg"]


def test_a_location_without_an_area_type_is_kept_but_not_analysed(
    client: TestClient, staff_headers: dict, department: Department, db: Session
) -> None:
    bare = Location(department_id=department.id, block="Z", floor="0")
    db.add(bare)
    db.commit()
    photo = upload(client, staff_headers, scene(15)).json()["id"]
    body = submit(client, staff_headers, bare, photo).json()
    assert body["analysis_status"] == "failed" and "area type" in body["error"]


def test_giving_the_location_an_area_type_puts_its_checks_on_the_queue(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    department: Department,
    db: Session,
) -> None:
    bare = Location(department_id=department.id, block="Z", floor="1")
    db.add(bare)
    db.commit()
    photo = upload(client, staff_headers, scene(16)).json()["id"]
    waiting = submit(client, staff_headers, bare, photo).json()
    summary = client.get("/api/v1/area-checks/review/summary", headers=admin_headers).json()
    assert summary["locations_without_area_type"] >= 1

    changed = client.patch(
        f"/api/v1/locations/{bare.id}", headers=admin_headers, json={"area_type": "ward"}
    )
    assert changed.status_code == 200, changed.text
    after = client.get(
        f"/api/v1/area-checks/submissions/{waiting['id']}", headers=staff_headers
    ).json()
    assert after["analysis_status"] == "queued" and after["area_type"] == "ward"
    assert after["error"] is None


def test_a_submission_answers_the_open_round(
    client: TestClient, staff: User, staff_headers: dict, location: Location, db: Session
) -> None:
    nothing = client.get(f"{BASE}/my/status", headers=staff_headers).json()
    assert nothing == {"due": None, "status": None, "default_location_id": None, "max_photos": 1}

    now = datetime.now(UTC)
    shift = AreaCheckShift(name="Morning", start_time=now.time().replace(microsecond=0))
    db.add(shift)
    db.flush()
    current = AreaCheckRound(
        shift_id=shift.id,
        shift_name="Morning",
        opens_at=now - timedelta(minutes=10),
        reminder_at=now + timedelta(minutes=50),
        closes_at=now + timedelta(minutes=110),
    )
    db.add(current)
    db.flush()
    assignment = AreaCheckAssignment(round_id=current.id, user_id=staff.id)
    db.add(assignment)
    staff.location_id = location.id
    db.commit()

    due = client.get(f"{BASE}/my/status", headers=staff_headers).json()
    assert due["due"]["id"] == current.id and due["due"]["shift_name"] == "Morning"
    assert due["status"] == "pending" and due["default_location_id"] == location.id

    photo = upload(client, staff_headers, scene(16)).json()["id"]
    body = submit(client, staff_headers, location, photo).json()
    assert body["round_id"] == current.id
    db.refresh(assignment)
    assert assignment.status == AssignmentStatus.SUBMITTED
    assert assignment.submission_id == body["id"]
    assert client.get(f"{BASE}/my/status", headers=staff_headers).json()["status"] == "submitted"

    # A second one in the same round is an extra check, not a second answer.
    extra = upload(client, staff_headers, scene(17)).json()["id"]
    assert submit(client, staff_headers, location, extra).json()["round_id"] is None


def test_who_may_see_a_submission(
    client: TestClient, staff_headers: dict, admin_headers: dict, location: Location, db: Session
) -> None:
    photo = upload(client, staff_headers, scene(18)).json()["id"]
    submission_id = submit(client, staff_headers, location, photo).json()["id"]
    stranger = auth_headers(client, make_user(db, "nosy", Role.STAFF))
    assert client.get(f"{BASE}/submissions/{submission_id}", headers=stranger).status_code == 404
    assert client.get(f"{BASE}/my/submissions", headers=stranger).json()["total"] == 0
    assert (
        client.get(f"{BASE}/submissions/{submission_id}", headers=admin_headers).status_code == 200
    )
    for path in ("my/status", "my/submissions", f"submissions/{submission_id}"):
        assert client.get(f"{BASE}/{path}").status_code == 401


def test_photos_never_submitted_are_removed(
    client: TestClient, staff_headers: dict, location: Location, storage: LocalStorage, db: Session
) -> None:
    kept = upload(client, staff_headers, scene(30)).json()["id"]
    submit(client, staff_headers, location, kept)
    dropped = upload(client, staff_headers, scene(31)).json()["id"]
    for photo_id in (kept, dropped):
        db.get(AreaCheckPhoto, photo_id).created_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()

    assert area_capture.prune_unsubmitted(db, storage) == 1
    db.commit()
    gone, still = db.get(AreaCheckPhoto, dropped), db.get(AreaCheckPhoto, kept)
    assert gone.purged_at is not None and not storage.exists(gone.storage_key)
    assert still.purged_at is None and storage.exists(still.storage_key)
    assert client.get(f"{BASE}/photos/{dropped}", headers=staff_headers).status_code == 404
    assert db.scalar(select(AreaCheckSubmission.id)) is not None


def test_a_check_goes_to_the_assigned_location_without_being_told(
    client: TestClient,
    staff: User,
    staff_headers: dict,
    location: Location,
    department: Department,
    db: Session,
) -> None:
    usual = Location(
        department_id=department.id, block="A", floor="2", room="Ward 9", area_type=AreaType.WARD
    )
    db.add(usual)
    db.commit()

    def send(seed: int) -> dict:
        photo = upload(client, staff_headers, scene(seed)).json()["id"]
        reply = client.post(
            f"{BASE}/submissions", json={"photo_ids": [photo]}, headers=staff_headers
        )
        assert reply.status_code == 201, reply.text
        return reply.json()

    # Nobody has set this person's location yet: the first place of their
    # department, rather than turning them away.
    assert send(41)["location"]["id"] == location.id
    staff.location_id = usual.id
    db.commit()
    assert send(42)["location"]["id"] == usual.id


def test_an_administrator_corrects_where_a_check_was_taken(
    client: TestClient,
    staff_headers: dict,
    admin_headers: dict,
    location: Location,
    department: Department,
    db: Session,
) -> None:
    from app.models import AreaCheckFlag, ChecklistItem
    from app.models.enums import AnalysisStatus, FlagDecision, Severity
    from app.services import area_checks

    area_checks.ensure_defaults(db)
    same_kind = Location(
        department_id=department.id, block="B", floor="1", room="Ward 4", area_type=AreaType.WARD
    )
    other_kind = Location(
        department_id=department.id, block="B", floor="1", room="Lab", area_type=AreaType.LABORATORY
    )
    db.add_all([same_kind, other_kind])
    db.commit()
    photo = upload(client, staff_headers, scene(51)).json()["id"]
    check = submit(client, staff_headers, location, photo).json()
    submission = db.get(AreaCheckSubmission, check["id"])
    submission.analysis_status = AnalysisStatus.COMPLETED
    item = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "SAF-06"))
    flag = AreaCheckFlag(
        submission_id=submission.id,
        photo_id=photo,
        checklist_item_id=item.id,
        location_id=location.id,
        department_id=department.id,
        severity=Severity.CRITICAL,
        confidence=0.9,
        description="Bare wires.",
        box={"x": 0.1, "y": 0.1, "width": 0.2, "height": 0.2},
    )
    db.add(flag)
    db.commit()
    url = f"{BASE}/submissions/{submission.id}"

    assert (
        client.patch(url, json={"location_id": same_kind.id}, headers=staff_headers).status_code
        == 403
    )
    assert client.patch(url, json={"location_id": 999999}, headers=admin_headers).status_code == 422

    # The same kind of area: the check and its flag simply move.
    moved = client.patch(url, json={"location_id": same_kind.id}, headers=admin_headers)
    assert moved.status_code == 200, moved.text
    assert moved.json()["location"]["id"] == same_kind.id
    assert moved.json()["analysis_status"] == "completed"
    db.refresh(flag)
    assert flag.location_id == same_kind.id

    # Another kind of area has another checklist: analysed again - and
    # nothing is lost (the owner, 2026-11-24). The flag moves and stays
    # pending; the earlier verdicts stay; only what is new is added.
    from app.models import AreaCheckPhoto
    from app.services import area_analysis
    from tests.test_area_analysis import FakeVision, answer

    stored = db.get(AreaCheckPhoto, photo)
    stored.results = {"WARD-ONLY": {"status": "ok", "confidence": 0.9}}
    db.commit()
    again = client.patch(url, json={"location_id": other_kind.id}, headers=admin_headers).json()
    assert again["analysis_status"] == "queued" and again["area_type"] == "laboratory"
    db.refresh(flag)
    assert (flag.location_id, flag.decision) == (other_kind.id, FlagDecision.PENDING)

    lab_codes = [i.code for i in area_checks.list_checklist(db, area_type=AreaType.LABORATORY)]
    assert "SAF-06" in lab_codes
    new_code = next(code for code in lab_codes if code != "SAF-06")
    reply = answer(codes=lab_codes, SAF_06="issue", **{new_code.replace("-", "_"): "issue"})
    job = area_analysis.claim_next(db)
    assert job == submission.id
    assert area_analysis.process(db, client.app.dependency_overrides[get_storage](), job,
                                 FakeVision(reply)) == AnalysisStatus.COMPLETED  # fmt: skip
    flags = db.scalars(
        select(AreaCheckFlag).where(AreaCheckFlag.submission_id == submission.id)
    ).all()
    codes = sorted(db.get(ChecklistItem, f.checklist_item_id).code for f in flags)
    assert codes == sorted(["SAF-06", new_code])  # the old flag kept, not raised twice
    assert flag.id in {f.id for f in flags}
    db.refresh(stored)
    assert "WARD-ONLY" in stored.results and new_code in stored.results  # merged
    db.refresh(submission)
    assert submission.outcome == "flagged"

    # Once a flag has been decided, the location is settled.
    flag.decision = FlagDecision.REJECTED
    db.commit()
    late = client.patch(url, json={"location_id": location.id}, headers=admin_headers)
    assert late.status_code == 409


def test_my_history_lists_checks_and_missed_ones_with_one_status_each(
    client: TestClient,
    staff: User,
    staff_headers: dict,
    location: Location,
    department: Department,
    db: Session,
) -> None:
    from app.models import AreaCheckFlag, ChecklistItem
    from app.models.enums import FlagDecision, Severity
    from app.services import area_checks

    area_checks.ensure_defaults(db)
    clean = upload(client, staff_headers, scene(30)).json()["id"]
    clean_check = submit(client, staff_headers, location, clean).json()["id"]
    dismissed = upload(client, staff_headers, scene(31)).json()["id"]
    dismissed_check = submit(client, staff_headers, location, dismissed).json()["id"]
    flagged = upload(client, staff_headers, scene(32)).json()["id"]
    flagged_check = submit(client, staff_headers, location, flagged).json()["id"]

    item = db.scalar(select(ChecklistItem).where(ChecklistItem.code == "SAF-06"))
    for check, photo, decision in (
        (dismissed_check, dismissed, FlagDecision.REJECTED),
        (flagged_check, flagged, FlagDecision.PENDING),
    ):
        db.add(
            AreaCheckFlag(
                submission_id=check,
                photo_id=photo,
                checklist_item_id=item.id,
                location_id=location.id,
                department_id=department.id,
                severity=Severity.CRITICAL,
                confidence=0.9,
                description="Bare wires.",
                box={"x": 0.1, "y": 0.1, "width": 0.2, "height": 0.2},
                decision=decision,
            )
        )
    # A round that closed yesterday without an answer, and one of somebody else's.
    asked = datetime.now(UTC) - timedelta(days=1)
    old = AreaCheckRound(
        shift_name="Morning",
        opens_at=asked,
        reminder_at=asked + timedelta(hours=1),
        closes_at=asked + timedelta(hours=2),
        closed_at=asked + timedelta(hours=2),
    )
    db.add(old)
    db.flush()
    other = make_user(db, "colleague", Role.STAFF, department_id=department.id)
    mine = AreaCheckAssignment(round_id=old.id, user_id=staff.id, status=AssignmentStatus.MISSED)
    db.add_all(
        [
            mine,
            AreaCheckAssignment(round_id=old.id, user_id=other.id, status=AssignmentStatus.MISSED),
        ]
    )
    db.commit()

    page = client.get(f"{BASE}/my/history", headers=staff_headers).json()
    assert page["total"] == 4
    # Newest first: the three sent just now, then yesterday's missed one.
    assert [(e["key"], e["status"]) for e in page["items"]] == [
        (f"s{flagged_check}", "problem"),
        (f"s{dismissed_check}", "ok"),
        (f"s{clean_check}", "ok"),
        (f"m{mine.id}", "missed"),
    ]
    first, last = page["items"][0], page["items"][-1]
    assert first["submission_id"] == flagged_check and first["photo"]["id"] == flagged
    assert set(first) == {"key", "at", "status", "submission_id", "photo"}
    assert last["submission_id"] is None and last["photo"] is None

    second = client.get(f"{BASE}/my/history?limit=2&offset=2", headers=staff_headers).json()
    assert [e["key"] for e in second["items"]] == [f"s{clean_check}", f"m{mine.id}"]

    theirs = client.get(f"{BASE}/my/history", headers=auth_headers(client, other)).json()
    assert [e["status"] for e in theirs["items"]] == ["missed"]
    assert client.get(f"{BASE}/my/history").status_code == 401


def test_one_person_cannot_hold_many_uploads_open(
    client: TestClient, staff_headers: dict, staff: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two of this person's uploads are already on their way (slowly): a
    third is turned away, so one account cannot fill the shared queue."""
    from app.api.v1.endpoints import area_capture as endpoint

    monkeypatch.setattr(endpoint, "_uploads_by_user", {staff.id: endpoint.UPLOADS_PER_USER})
    refused = upload(client, staff_headers, scene(7))
    assert refused.status_code == 429 and refused.headers["retry-after"] == "10"
    # Others are not affected, and the person's own count is untouched.
    assert endpoint._uploads_by_user == {staff.id: endpoint.UPLOADS_PER_USER}


def test_with_no_assigned_place_a_check_goes_where_it_can_be_analysed(db: Session) -> None:
    # Since the wards became places of six departments, a department's first
    # place is often a plant room: no kind of area, so no checklist.
    department = Department(name="Islamabad Hospital (Main)", code="D-IH")
    db.add(department)
    db.flush()
    plant_room = Location(department_id=department.id, block="Main", floor="G", room="Plant")
    db.add(plant_room)
    db.flush()
    ward = Location(
        department_id=department.id, block="Main", floor="1", room="MW-1", area_type=AreaType.WARD
    )
    db.add(ward)
    person = make_user(db, "wardstaff", Role.STAFF, department_id=department.id)
    db.commit()
    assert area_capture.assigned_location(db, person).id == ward.id

    ward.area_type = None  # no place with a checklist: still not turned away
    db.commit()
    assert area_capture.assigned_location(db, person).id == plant_room.id
