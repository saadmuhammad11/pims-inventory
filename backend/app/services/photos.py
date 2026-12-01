"""Photo processing: validate, auto-orient, compress, thumbnail."""

import io
import threading
import uuid
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import PhotoKind
from app.models.item import ItemPhoto
from app.storage import Storage

# What phone cameras and browsers produce. MPO is the multi-frame JPEG some
# Android cameras write. The real format is detected from the bytes; the
# client-supplied content type and file name are never trusted.
ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}
HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1", b"avif"}
MAX_PIXELS = 60_000_000  # ~60 MP; anything larger is refused before decoding fully
# PNG and WebP cannot be decoded at reduced scale the way JPEG can: the whole
# picture is unpacked (4 bytes a pixel with transparency, then copied again
# to flatten it). A small file padded past the ratio check below could
# otherwise cost ~800 MB at 60 MP. No phone photo or screenshot comes near this.
MAX_PIXELS_LOSSLESS = 24_000_000
# A real photograph does not compress below ~1 byte per 40 pixels (a 48 MP
# phone JPEG is several MB). A few KB claiming tens of megapixels is a
# decompression bomb: decoding it would take hundreds of MB of memory.
BOMB_PIXELS = 4_000_000  # below this size the ratio is not checked
MAX_PIXELS_PER_BYTE = 400
# Decodes at a time in this process: each can hold a few hundred MB.
DECODE_SLOTS = threading.BoundedSemaphore(4)
OUTPUT_CONTENT_TYPE = "image/jpeg"


class InvalidImage(Exception):
    pass


@dataclass(frozen=True)
class ProcessedImage:
    main: bytes
    thumbnail: bytes


def _to_jpeg(image: Image.Image, max_dimension: int, quality: int) -> bytes:
    resized = image.copy()
    resized.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    # No exif= argument: metadata (including GPS position) is dropped.
    resized.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buffer.getvalue()


def sniff(data: bytes) -> str | None:
    """The image type according to the file's first bytes, or None. Checked
    before anything is decoded: the name and content type a client sends say
    nothing reliable about what the bytes are."""
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    if data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return "HEIC"
    return None


def load_image(data: bytes) -> Image.Image:
    """Checks that the bytes really are an acceptable image and returns it
    decoded, upright and in RGB. Raises InvalidImage otherwise."""
    kind = sniff(data)
    if kind == "HEIC":
        raise InvalidImage(
            "HEIC photos are not accepted. Send JPEG: on an iPhone set Camera > Formats to "
            "'Most Compatible', or convert the photo in the app before uploading"
        )
    if kind is None:
        raise InvalidImage("Only JPEG, PNG and WebP images are accepted")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            if image.format not in ALLOWED_FORMATS:
                raise InvalidImage("Only JPEG, PNG and WebP images are accepted")
            pixels = image.width * image.height
            if pixels > MAX_PIXELS or (
                image.format in ("PNG", "WEBP") and pixels > MAX_PIXELS_LOSSLESS
            ):
                raise InvalidImage("Image dimensions are too large")
            if pixels > BOMB_PIXELS and pixels > len(data) * MAX_PIXELS_PER_BYTE:
                raise InvalidImage("This is not a photograph (far too small a file for its size)")
            if image.format in ("JPEG", "MPO"):
                # Decode a large JPEG at reduced scale straight away: nothing
                # larger than the stored size is ever needed.
                side = get_settings().photo_max_dimension
                image.draft("RGB", (side, side))
            image.load()
    except InvalidImage:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
        ValueError,
    ) as exc:
        raise InvalidImage("File is not a readable image") from exc

    # Phones store the sensor image plus an EXIF "rotate me" flag; bake the
    # rotation in, since the EXIF data is about to be discarded.
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, "white")
        flattened.paste(rgba, mask=rgba.getchannel("A"))
        image = flattened
    elif image.mode != "RGB":
        image = image.convert("RGB")
    return image


def process_image(data: bytes) -> ProcessedImage:
    settings = get_settings()
    with DECODE_SLOTS:
        return _process(data, settings)


def _process(data: bytes, settings: Any) -> ProcessedImage:
    image = load_image(data)
    return ProcessedImage(
        main=_to_jpeg(image, settings.photo_max_dimension, quality=85),
        thumbnail=_to_jpeg(image, settings.photo_thumbnail_dimension, quality=80),
    )


def store_photo(
    db: Session,
    storage: Storage,
    data: bytes,
    *,
    kind: PhotoKind,
    uploaded_by_id: int,
    item_id: int | None,
) -> ItemPhoto:
    """Processes and stores one image and adds its row to the session."""
    processed = process_image(data)
    name = uuid.uuid4().hex
    storage_key = f"photos/{name[:2]}/{name}.jpg"
    thumbnail_key = f"photos/{name[:2]}/{name}_thumb.jpg"
    storage.save(storage_key, io.BytesIO(processed.main))
    storage.save(thumbnail_key, io.BytesIO(processed.thumbnail))

    photo = ItemPhoto(
        item_id=item_id,
        storage_key=storage_key,
        thumbnail_key=thumbnail_key,
        kind=kind,
        content_type=OUTPUT_CONTENT_TYPE,
        size_bytes=len(processed.main),
        uploaded_by_id=uploaded_by_id,
    )
    db.add(photo)
    return photo


def prune_unattached(db: Session, storage: Storage, *, older_than_hours: int = 48) -> int:
    """Photos uploaded for an item that was then never saved (the form was
    abandoned). After two days they are marked deleted and their files removed.
    Photos attached to an item are never touched.

    A photo being claimed right now (`POST /items`, a problem report: both
    lock it) is skipped, and one claimed while this ran is no longer
    unattached when its lock is taken. Files go only after the commit, so a
    failed commit leaves them in place. Commits."""
    cutoff = datetime.now(UTC) - timedelta(hours=older_than_hours)
    abandoned = db.scalars(
        select(ItemPhoto)
        .where(
            ItemPhoto.item_id.is_(None),
            ItemPhoto.deleted_at.is_(None),
            ItemPhoto.created_at < cutoff,
        )
        .with_for_update(skip_locked=True)
    ).all()
    keys = []
    for photo in abandoned:
        photo.deleted_at = datetime.now(UTC)
        keys += [photo.storage_key, photo.thumbnail_key]
    db.commit()
    for key in keys:
        if storage.exists(key):
            storage.delete(key)
    return len(abandoned)
