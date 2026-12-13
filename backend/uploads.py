"""Verification document storage.

Files are saved under UPLOAD_FOLDER/verification/ with random names, outside
any public folder. They are only ever sent back through the admin-only route
GET /api/admin/documents/<id>.
"""
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage

SUBDIR = "verification"

# extension -> (content type, check on the first bytes of the file)
ALLOWED = {
    "pdf": ("application/pdf", lambda b: b.startswith(b"%PDF-")),
    "png": ("image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    "jpg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "webp": ("image/webp", lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
}
EXT_ALIASES = {"jpeg": "jpg"}
STORED_NAME = re.compile(r"^verification/[0-9a-f]{32}\.(pdf|png|jpg|webp)$")


class UploadError(ValueError):
    pass


@dataclass
class Upload:
    data: bytes
    ext: str
    display_name: str
    kind: str


def _detect(data: bytes) -> str | None:
    for ext, (_, check) in ALLOWED.items():
        if check(data[:16]):
            return ext
    return None


def read_upload(file: FileStorage | None, kind: str) -> Upload | None:
    """Validate one uploaded file. Returns None when no file was sent."""
    if file is None or not file.filename:
        return None
    max_bytes = current_app.config["MAX_DOCUMENT_MB"] * 1024 * 1024
    data = file.read(max_bytes + 1)
    if not data:
        return None
    if len(data) > max_bytes:
        raise UploadError(f"Each document must be {current_app.config['MAX_DOCUMENT_MB']} MB or smaller.")
    claimed = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    claimed = EXT_ALIASES.get(claimed, claimed)
    actual = _detect(data)
    # The file's real contents decide the type, and they must agree with its name.
    if actual is None or claimed not in ALLOWED or claimed != actual:
        raise UploadError("Documents must be PDF, JPG, PNG or WebP files.")
    display = os.path.basename(file.filename.replace("\\", "/")).strip()[:160] or f"document.{actual}"
    kind = (kind or display).strip()[:80]
    return Upload(data=data, ext=actual, display_name=display, kind=kind)


def _root() -> Path:
    return Path(current_app.config["UPLOAD_FOLDER"]).resolve()


def save(upload: Upload) -> str:
    """Write the file and return its stored path, e.g. 'verification/<hex>.pdf'."""
    folder = _root() / SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"{SUBDIR}/{uuid.uuid4().hex}.{upload.ext}"
    with open(_root() / rel, "xb") as fh:
        fh.write(upload.data)
    return rel


def remove(paths: list[str]) -> None:
    for rel in paths:
        try:
            resolve(rel).unlink(missing_ok=True)
        except (OSError, UploadError):
            pass


def resolve(rel: str) -> Path:
    """Map a stored path to the file on disk, refusing anything outside the folder."""
    if not rel or not STORED_NAME.match(rel):
        raise UploadError("Unknown document path.")
    path = (_root() / rel).resolve()
    if _root() not in path.parents:
        raise UploadError("Unknown document path.")
    return path


def content_type(rel: str) -> str:
    return ALLOWED[rel.rsplit(".", 1)[-1]][0]


# ---------------------------------------------------------------- food photos
MENU_SUBDIR = "menu"
MENU_NAME = re.compile(r"^[0-9a-f]{32}\.(png|jpg|webp)$")
MAX_PHOTO_BYTES = 400 * 1024  # the browser shrinks photos to 800px JPEGs first
UNSPLASH_PREFIX = "https://images.unsplash.com/"


def save_menu_photo(image: str | None) -> str | None:
    """Turn the frontend's image value into what menu_items.image_url stores.

    - "" / None          -> None (use the default photo)
    - Unsplash URL       -> kept as is
    - data:image/...     -> decoded, checked, saved; returns "/media/menu/<file>"
    - "/media/menu/..."  -> an already-saved photo, kept as is
    """
    import base64
    import binascii

    value = (image or "").strip()
    if not value:
        return None
    if value.startswith(UNSPLASH_PREFIX):
        if len(value) > 255:
            raise UploadError("That image link is too long.")
        return value
    if value.startswith("/media/menu/") and MENU_NAME.match(value.rsplit("/", 1)[-1]):
        return value
    if not value.startswith("data:image/") or ";base64," not in value:
        raise UploadError("Upload the photo as a JPG or PNG file.")
    try:
        data = base64.b64decode(value.split(";base64,", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        raise UploadError("That photo could not be read. Try another file.")
    if len(data) > MAX_PHOTO_BYTES:
        raise UploadError("That photo is too large. Choose a smaller image.")
    ext = _detect(data)
    if ext not in ("png", "jpg", "webp"):
        raise UploadError("Upload the photo as a JPG or PNG file.")
    folder = _root() / MENU_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(folder / name, "xb") as fh:
        fh.write(data)
    return f"/media/menu/{name}"


def menu_photo_path(name: str) -> Path:
    if not MENU_NAME.match(name or ""):
        raise UploadError("Unknown photo.")
    path = (_root() / MENU_SUBDIR / name).resolve()
    if _root() not in path.parents:
        raise UploadError("Unknown photo.")
    return path



# ---------------------------------------------------------------- campus event images (3:4)
EVENT_SUBDIR = "events"
EVENT_NAME = re.compile(r"^events/[0-9a-f]{32}\.(png|jpg|webp)$")
EVENT_IMAGE_MAX_BYTES = 5 * 1024 * 1024
EVENT_RATIO = (3, 4)            # width : height, the same for stall images and movie posters
EVENT_RATIO_TOLERANCE = 0.01    # 1%: a 1080x1440 crop rounded by a pixel still passes
EVENT_MIN_SIZE = (300, 400)     # smaller than this looks blurry on the cards


def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) read from a PNG, JPEG or WebP header, without decoding the image."""
    import struct

    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return w, h
    if data.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            if marker == 0xFF:
                i += 1
                continue
            (length,) = struct.unpack(">H", data[i + 2:i + 4])
            # SOF0-SOF15, except DHT (C4), JPG (C8) and DAC (CC)
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + length
        return None
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            b = data[21:25]
            w = 1 + (((b[1] & 0x3F) << 8) | b[0])
            h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            return w, h
    return None


def read_event_image(file: FileStorage | None) -> tuple[bytes, str] | None:
    """Check an uploaded stall image or movie poster. Returns (data, ext), or None when none was sent.

    Rules: JPG, PNG or WebP (by content, matching the file name), at most 5 MB,
    at least 300x400 pixels and a 3:4 portrait ratio (within 1%).
    """
    if file is None or not file.filename:
        return None
    data = file.read(EVENT_IMAGE_MAX_BYTES + 1)
    if not data:
        return None
    if len(data) > EVENT_IMAGE_MAX_BYTES:
        raise UploadError("The image must be 5 MB or smaller.")
    claimed = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    claimed = EXT_ALIASES.get(claimed, claimed)
    actual = _detect(data)
    if actual not in ("jpg", "png", "webp") or claimed != actual:
        raise UploadError("The image must be a JPG, JPEG, PNG or WebP file.")
    size = image_size(data)
    if not size or not all(size):
        raise UploadError("That image could not be read. Try another file.")
    w, h = size
    if w < EVENT_MIN_SIZE[0] or h < EVENT_MIN_SIZE[1]:
        raise UploadError("The image is too small. Use at least 300 x 400 pixels (1080 x 1440 recommended).")
    want = EVENT_RATIO[0] / EVENT_RATIO[1]
    if abs(w / h - want) / want > EVENT_RATIO_TOLERANCE:
        raise UploadError(f"The image must be a 3:4 portrait (e.g. 1080 x 1440). This one is {w} x {h}.")
    return data, actual


def save_event_image(data: bytes, ext: str) -> str:
    folder = _root() / EVENT_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"{EVENT_SUBDIR}/{uuid.uuid4().hex}.{ext}"
    with open(_root() / rel, "xb") as fh:
        fh.write(data)
    return rel


def event_image_path(rel: str) -> Path:
    if not EVENT_NAME.match(rel or ""):
        raise UploadError("Unknown image.")
    path = (_root() / rel).resolve()
    if _root() not in path.parents:
        raise UploadError("Unknown image.")
    return path


# ---------------------------------------------------------------- profile pictures
AVATAR_SUBDIR = "avatars"
AVATAR_NAME = re.compile(r"^[0-9a-f]{32}\.(png|jpg|webp)$")
AVATAR_MAX_BYTES = 300 * 1024  # the browser crops and shrinks it to a 320px square JPEG first


def save_avatar(image: str | None) -> str:
    """Check a data:image/... profile picture, save it and return "/media/avatars/<file>"."""
    import base64
    import binascii

    value = (image or "").strip()
    if not value.startswith("data:image/") or ";base64," not in value:
        raise UploadError("Upload your photo as a JPG, PNG or WebP image.")
    try:
        data = base64.b64decode(value.split(";base64,", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        raise UploadError("That photo could not be read. Try another file.")
    if len(data) > AVATAR_MAX_BYTES:
        raise UploadError("That photo is too large. Choose a smaller image.")
    ext = _detect(data)
    if ext not in ("png", "jpg", "webp"):
        raise UploadError("Upload your photo as a JPG, PNG or WebP image.")
    folder = _root() / AVATAR_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(folder / name, "xb") as fh:
        fh.write(data)
    return f"/media/avatars/{name}"


def avatar_path(name: str) -> Path:
    if not AVATAR_NAME.match(name or ""):
        raise UploadError("Unknown photo.")
    path = (_root() / AVATAR_SUBDIR / name).resolve()
    if _root() not in path.parents:
        raise UploadError("Unknown photo.")
    return path


def remove_avatar(url: str | None) -> None:
    """Delete a saved profile picture file; anything else is ignored."""
    if not url or not url.startswith("/media/avatars/"):
        return
    try:
        avatar_path(url.rsplit("/", 1)[-1]).unlink(missing_ok=True)
    except (OSError, UploadError):
        pass


# ---------------------------------------------------------------- cafeteria promotions (routes/promotions.py)
# Explore Foods ads: 16:9 (1200 x 675 recommended). Featured foods: 4:3 (800 x 600 recommended).
# JPG, PNG or WebP by content (matching the file name), at most 5 MB, the ratio within 1%.
PROMO_IMAGE_MAX_BYTES = 5 * 1024 * 1024
PROMO_SPECS = {
    "ads": {"ratio": (16, 9), "recommended": (1200, 675), "minimum": (640, 360)},
    "featured": {"ratio": (4, 3), "recommended": (800, 600), "minimum": (400, 300)},
}
PROMO_NAME = re.compile(r"^(ads|featured)/[0-9a-f]{32}\.(png|jpg|webp)$")


def read_promo_image(file: FileStorage | None, kind: str) -> tuple[bytes, str] | None:
    """Check an uploaded ad (kind 'ads') or featured-food (kind 'featured') image. None when none was sent."""
    spec = PROMO_SPECS[kind]
    if file is None or not file.filename:
        return None
    data = file.read(PROMO_IMAGE_MAX_BYTES + 1)
    if not data:
        return None
    if len(data) > PROMO_IMAGE_MAX_BYTES:
        raise UploadError("The image must be 5 MB or smaller.")
    claimed = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    claimed = EXT_ALIASES.get(claimed, claimed)
    actual = _detect(data)
    if actual not in ("jpg", "png", "webp") or claimed != actual:
        raise UploadError("The image must be a JPG, JPEG, PNG or WebP file.")
    size = image_size(data)
    if not size or not all(size):
        raise UploadError("That image could not be read. Try another file.")
    w, h = size
    (rw, rh), (mw, mh), (bw, bh) = spec["ratio"], spec["minimum"], spec["recommended"]
    if w < mw or h < mh:
        raise UploadError(f"The image is too small. Use at least {mw} x {mh} pixels ({bw} x {bh} recommended).")
    want = rw / rh
    if abs(w / h - want) / want > EVENT_RATIO_TOLERANCE:
        raise UploadError(f"The image must be {rw}:{rh} (e.g. {bw} x {bh}). This one is {w} x {h}.")
    return data, actual


def save_promo_image(kind: str, data: bytes, ext: str) -> str:
    folder = _root() / kind
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"{kind}/{uuid.uuid4().hex}.{ext}"
    with open(_root() / rel, "xb") as fh:
        fh.write(data)
    return rel


def promo_image_path(rel: str) -> Path:
    if not PROMO_NAME.match(rel or ""):
        raise UploadError("Unknown image.")
    path = (_root() / rel).resolve()
    if _root() not in path.parents:
        raise UploadError("Unknown image.")
    return path


def remove_promo_image(rel: str | None) -> None:
    if not rel:
        return
    try:
        promo_image_path(rel).unlink(missing_ok=True)
    except (OSError, UploadError):
        pass
