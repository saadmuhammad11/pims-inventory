"""Blurs faces (and, when asked, readable text) in a photograph.

This runs on the decoded image in memory, before anything is stored or sent
to the vision model. The caller must never keep, log or write the image it
passed in - only what `anonymise` returns.

Detection errs on the side of blurring too much. YuNet (OpenCV's face
detector) is run several times over each picture:

- on the whole picture, at two sizes (near faces and middle-distance ones);
- on a contrast-stretched copy, because wards are often dim;
- on enlarged, overlapping tiles - a coarse grid and a fine one - so small
  faces at the far end of a room are large enough to be found.

- on the whole picture turned a quarter turn each way and upside down, since
  the detector only knows upright faces and a patient in bed is not upright.

Every hit from any pass is blurred - there is no vote, and the score needed
is well below the detector's default - and each box is enlarged first so
hair, ears and chin go too.

A face detector needs to see a face. A nurse in a mask and cap seen from the
side, or someone looking away, gives it too little - so there is a second
net: a person detector (YOLOX), and the part of every person found where the
head must be is blurred as well, whether or not a face was seen there. That
blurs more than is strictly needed, on purpose.

No detector finds every face: one only a few pixels across, or a person the
second net does not recognise as a person (mostly hidden under a blanket,
say), can be missed. `anonymise` raises `PrivacyError` if
anything goes wrong, and the caller refuses the upload: a photo is never
stored on the assumption that it was probably fine.
"""

import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# OpenCV warns on every detector it creates; that would be a line per pass in the log.
cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)

MODELS = Path(__file__).resolve().parent.parent / "vision_models"
FACE_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"
TEXT_MODEL = MODELS / "text_detection_en_ppocrv3_2023may.onnx"
PERSON_MODEL = MODELS / "object_detection_yolox_2022nov.onnx"  # YOLOX-S, COCO

# Scores a detection needs. The library's own default is 0.9 and 0.7 is usual;
# these are lower on purpose - a false hit costs a blurred patch, a miss costs
# someone's privacy. They are not lower still because, measured on test
# pictures, below about 0.5 the detector starts blurring clothing and walls
# (up to 40% of a close-up), which hides the very things the checklist is
# about, while faces down to 22 pixels wide are still found at 0.6.
FACE_SCORE = 0.5
ENHANCED_FACE_SCORE = 0.6  # the contrast-stretched copy invents more
TILE_FACE_SCORE = 0.6
# In a tile, a "face" wider than this share of the tile is not believed: faces
# that large are the whole-picture passes' job, where they score far higher.
TILE_MAX_FACE_SHARE = 0.3
WHOLE_SIDES = (1600, 800)  # the whole picture, at these longest sides
# (tiles per side, enlargement): a coarse pass and a fine one for distant faces.
TILE_PASSES = ((2, 1.8), (3, 2.0))
TILE_OVERLAP = 0.25  # so a face on a seam is whole in one of the tiles
MAX_ROUNDS = 3  # detect-and-blur is repeated until nothing more is found

# Rotated copies of the whole picture: a quarter turn each way finds the face
# of someone lying down, upside down the face of someone leaning over a bed.
ROTATED_FACE_SCORE = 0.6
ROTATIONS = (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180)

# The person detector. A low score on purpose: a coat on a hook taken for a
# person costs one blurred patch.
PERSON_SCORE = 0.3
PERSON_INPUT = 640  # the model's fixed input, square
PERSON_TILES = 2  # besides the whole picture: this many tiles per side
PERSON_TILE_MAX_SHARE = 0.7  # of a tile's height; taller people are the whole pass's

Box = tuple[int, int, int, int]  # x, y, width, height


class PrivacyError(Exception):
    """The image could not be made safe to keep."""


@dataclass(frozen=True)
class Anonymised:
    image: Image.Image
    faces: int  # distinct faces blurred (overlapping detections counted once)
    text_regions: int  # regions blurred as text (0 when the text pass is off)


def _yunet(bgr: np.ndarray, score: float) -> list[Box]:
    height, width = bgr.shape[:2]
    # A new detector each time: the object is not safe to share between threads.
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (width, height), score, 0.3, 5000)
    _, found = detector.detect(bgr)
    if found is None:
        return []
    return [(int(f[0]), int(f[1]), int(f[2]), int(f[3])) for f in found]


def _scaled(bgr: np.ndarray, max_side: int) -> tuple[np.ndarray, float]:
    height, width = bgr.shape[:2]
    scale = min(1.0, max_side / max(height, width))
    if scale == 1.0:
        return bgr, 1.0
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return cv2.resize(bgr, size, interpolation=cv2.INTER_AREA), scale


def _whole_image_faces(bgr: np.ndarray) -> list[Box]:
    boxes: list[Box] = []
    for side in WHOLE_SIDES:
        small, scale = _scaled(bgr, side)
        boxes += [_rescale(box, 1 / scale) for box in _yunet(small, FACE_SCORE)]
    # Again with the contrast stretched: faces in a dim room or against a window.
    small, scale = _scaled(bgr, WHOLE_SIDES[0])
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    brightened = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    boxes += [_rescale(box, 1 / scale) for box in _yunet(brightened, ENHANCED_FACE_SCORE)]
    # And turned: the detector does not know a face on its side.
    height, width = small.shape[:2]
    for rotation in ROTATIONS:
        for box in _yunet(cv2.rotate(small, rotation), ROTATED_FACE_SCORE):
            boxes.append(_rescale(_unrotated(box, rotation, width, height), 1 / scale))
    return boxes


def _unrotated(box: Box, rotation: int, width: int, height: int) -> Box:
    """A box found in a rotated copy, in the coordinates of the picture it
    was rotated from (`width` x `height`)."""
    x, y, w, h = box
    if rotation == cv2.ROTATE_90_CLOCKWISE:
        return y, height - (x + w), h, w
    if rotation == cv2.ROTATE_90_COUNTERCLOCKWISE:
        return width - (y + h), x, h, w
    return width - (x + w), height - (y + h), w, h


_local = threading.local()  # a cv2.dnn net must not be shared between threads


def _person_net() -> cv2.dnn.Net:
    net = getattr(_local, "person_net", None)
    if net is None:
        net = _local.person_net = cv2.dnn.readNet(str(PERSON_MODEL))
    return net


def _person_grid() -> tuple[np.ndarray, np.ndarray]:
    """YOLOX answers per grid cell; these turn its numbers into pixels."""
    grids, strides = [], []
    for stride in (8, 16, 32):
        size = PERSON_INPUT // stride
        xv, yv = np.meshgrid(np.arange(size), np.arange(size))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((size * size, 1), stride))
    return np.concatenate(grids), np.concatenate(strides)


_PERSON_GRID, _PERSON_STRIDES = _person_grid()


def _people_in(bgr: np.ndarray) -> list[Box]:
    """People in one picture (or one tile of it), as boxes in its pixels."""
    height, width = bgr.shape[:2]
    ratio = min(PERSON_INPUT / height, PERSON_INPUT / width)
    resized = cv2.resize(
        cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
        (max(1, int(width * ratio)), max(1, int(height * ratio))),
        interpolation=cv2.INTER_LINEAR,
    )
    padded = np.full((PERSON_INPUT, PERSON_INPUT, 3), 114, dtype=np.float32)
    padded[: resized.shape[0], : resized.shape[1]] = resized
    net = _person_net()
    net.setInput(np.transpose(padded, (2, 0, 1))[np.newaxis])
    found = net.forward()[0]
    scores = found[:, 4] * found[:, 5]  # is something x is a person (COCO class 0)
    keep = scores >= PERSON_SCORE
    if not keep.any():
        return []
    found, scores = found[keep], scores[keep]
    grid, strides = _PERSON_GRID[keep], _PERSON_STRIDES[keep]
    centre = (found[:, :2] + grid) * strides / ratio
    size = np.exp(found[:, 2:4]) * strides / ratio
    corners = centre - size / 2
    rects = [[int(x), int(y), int(w), int(h)] for (x, y), (w, h) in zip(corners, size, strict=True)]
    chosen = cv2.dnn.NMSBoxes(rects, scores.tolist(), PERSON_SCORE, 0.5)
    return [tuple(rects[int(i)]) for i in np.asarray(chosen).flatten()]


def _people(bgr: np.ndarray) -> list[Box]:
    """Everyone the person detector finds: in the whole picture, and in
    overlapping tiles so that people at the far end of a ward count too."""
    height, width = bgr.shape[:2]
    boxes = _people_in(bgr)
    grid = PERSON_TILES
    tile_w = int(width / (grid - (grid - 1) * TILE_OVERLAP))
    tile_h = int(height / (grid - (grid - 1) * TILE_OVERLAP))
    edge = 0.03  # of the tile: nearer than this to a cut is "cut off there"
    for row in range(grid):
        for column in range(grid):
            x0 = min(int(column * tile_w * (1 - TILE_OVERLAP)), width - tile_w)
            y0 = min(int(row * tile_h * (1 - TILE_OVERLAP)), height - tile_h)
            for x, y, w, h in _people_in(bgr[y0 : y0 + tile_h, x0 : x0 + tile_w]):
                # A tile cuts through people. Someone cut off at the top or
                # the side of a tile (where the picture goes on) has no head
                # in this box - "the top of the box" would be their chest.
                # They are whole in the next tile or in the whole picture.
                cut = (
                    (y0 > 0 and y < edge * tile_h)
                    or (x0 > 0 and x < edge * tile_w)
                    or (x0 + tile_w < width and x + w > (1 - edge) * tile_w)
                )
                # Nor is a tile the place for someone who fills it: the
                # whole-picture pass sees them properly.
                if not cut and h <= PERSON_TILE_MAX_SHARE * tile_h:
                    boxes.append((x + x0, y + y0, w, h))
    return boxes


def _head_zones(person: Box) -> list[Box]:
    """Where the head of the person in this box must be. Generous: the box
    says where the body is, not which way it faces."""
    x, y, w, h = person
    if w > 1.3 * h:
        # Lying down: the head is at one end, and the box does not say which.
        end = max(int(0.3 * w), min(w, h))
        return [(x, y, end, h), (x + w - end, y, end, h)]
    # Upright - standing, sitting, or cut off by the edge of the picture. The
    # head is at the top; how much of the box it takes depends on how much of
    # the body is in it, which the box's shape gives away.
    depth = int(min(max(0.5 * w, 0.2 * h), 0.4 * h))
    return [(x, y, w, max(depth, 2))]


def _tile_faces(bgr: np.ndarray) -> list[Box]:
    """Small and distant faces: look again at enlarged pieces of the picture."""
    height, width = bgr.shape[:2]
    boxes: list[Box] = []
    for grid, enlargement in TILE_PASSES:
        tile_w = int(width / (grid - (grid - 1) * TILE_OVERLAP))
        tile_h = int(height / (grid - (grid - 1) * TILE_OVERLAP))
        for row in range(grid):
            for column in range(grid):
                x0 = min(int(column * tile_w * (1 - TILE_OVERLAP)), width - tile_w)
                y0 = min(int(row * tile_h * (1 - TILE_OVERLAP)), height - tile_h)
                tile = bgr[y0 : y0 + tile_h, x0 : x0 + tile_w]
                enlarged = cv2.resize(
                    tile, None, fx=enlargement, fy=enlargement, interpolation=cv2.INTER_CUBIC
                )
                for box in _yunet(enlarged, TILE_FACE_SCORE):
                    x, y, w, h = _rescale(box, 1 / enlargement)
                    if w <= TILE_MAX_FACE_SHARE * tile_w:
                        boxes.append((x + x0, y + y0, w, h))
    return boxes


def _rescale(box: Box, factor: float) -> Box:
    x, y, w, h = box
    return round(x * factor), round(y * factor), round(w * factor), round(h * factor)


def _grown(box: Box, width: int, height: int) -> Box | None:
    """The box with a margin for hair, ears and chin, clipped to the picture."""
    x, y, w, h = box
    left = max(0, int(x - 0.3 * w))
    top = max(0, int(y - 0.45 * h))
    right = min(width, int(x + 1.3 * w))
    bottom = min(height, int(y + 1.3 * h))
    if right - left < 2 or bottom - top < 2:
        return None
    return left, top, right - left, bottom - top


def _clipped(box: Box, width: int, height: int) -> Box | None:
    x, y, w, h = box
    left, top = max(0, x), max(0, y)
    right, bottom = min(width, x + w), min(height, y + h)
    if right - left < 2 or bottom - top < 2:
        return None
    return left, top, right - left, bottom - top


def _overlap(a: Box, b: Box) -> bool:
    """Do the two boxes share a fair part (a fifth) of the smaller one?"""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return False
    return width * height >= 0.2 * min(a[2] * a[3], b[2] * b[3])


def _obscure(bgr: np.ndarray, box: Box) -> None:
    """Replaces a region with a few flat blocks, then smooths them. What was
    there cannot be recovered: the detail is thrown away, not just softened."""
    x, y, w, h = box
    region = bgr[y : y + h, x : x + w]
    blocks = cv2.resize(region, (4, 4), interpolation=cv2.INTER_AREA)
    coarse = cv2.resize(blocks, (w, h), interpolation=cv2.INTER_LINEAR)
    kernel = max(3, (min(w, h) // 3) | 1)
    bgr[y : y + h, x : x + w] = cv2.GaussianBlur(coarse, (kernel, kernel), 0)


def _text_regions(bgr: np.ndarray) -> list[Box]:
    detector = cv2.dnn.TextDetectionModel_DB(str(TEXT_MODEL))
    detector.setBinaryThreshold(0.3)
    detector.setPolygonThreshold(0.5)
    detector.setUnclipRatio(2.0)
    detector.setMaxCandidates(500)
    detector.setInputParams(
        scale=1.0 / 255.0, size=(960, 960), mean=(122.67891434, 116.66876762, 104.00698793)
    )
    polygons, _ = detector.detect(bgr)
    boxes = []
    for polygon in polygons:
        x, y, w, h = cv2.boundingRect(np.asarray(polygon, dtype=np.int32))
        boxes.append((int(x), int(y), int(w), int(h)))
    return boxes


def find_faces(image: Image.Image) -> list[Box]:
    """Every region the face detector thinks is a face (not yet enlarged)."""
    bgr = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    return [*_whole_image_faces(bgr), *_tile_faces(bgr)]


def anonymise(image: Image.Image, *, blur_text: bool = False) -> Anonymised:
    """Returns a copy with every detected face (and, with `blur_text`, every
    detected line of text) made unreadable. Raises PrivacyError on any failure."""
    try:
        bgr = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        if min(height, width) < 64:
            raise PrivacyError("The image is too small")
        # Text is looked for before anything is blurred (a blur holds no text).
        text = _text_regions(bgr) if blur_text else []
        people: list[Box] = []  # one enlarged box per distinct face, for the count
        # The second net first, on the picture as taken: the head of every
        # person found, whether or not a face can be seen there.
        heads = [zone for person in _people(bgr) for zone in _head_zones(person)]
        # Blur, then look again: a face only partly covered the first time, or
        # found at a different scale once its neighbour is gone, is caught by
        # the next round. A picture with nobody in it costs one round.
        for _ in range(MAX_ROUNDS):
            faces = [*_whole_image_faces(bgr), *_tile_faces(bgr)]
            if not faces and not heads:
                break
            # A head zone is already generous: only clipped to the picture.
            # Heads first, so that a face inside one is not counted twice.
            regions = [_clipped(zone, width, height) for zone in heads]
            regions += [_grown(box, width, height) for box in faces]
            heads = []
            for grown in regions:
                if grown is None:
                    continue
                _obscure(bgr, grown)
                # The passes overlap, and a head is usually found by both
                # nets: regions that share ground are one person.
                if not any(_overlap(seen, grown) for seen in people):
                    people.append(grown)
        for x, y, w, h in text:
            clipped = _grown((x, y, w, h), width, height)
            if clipped is not None:
                _obscure(bgr, clipped)
        return Anonymised(
            image=Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)),
            faces=len(people),
            text_regions=len(text),
        )
    except PrivacyError:
        raise
    except Exception as exc:  # cv2 raises its own error types; none may leak the image
        raise PrivacyError("The photo could not be checked for faces") from exc


def dhash(image: Image.Image) -> str:
    """A 64-bit difference hash as 16 hex digits. The same picture - resized,
    re-compressed - gives the same hash, or one a bit or two away."""
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = np.asarray(small, dtype=np.int16)
    bits = (pixels[:, 1:] > pixels[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hash_distance(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()
