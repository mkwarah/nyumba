"""Photo intake.

Every upload is re-encoded to a modest JPEG plus a small thumbnail. Mobile data
in Malawi is expensive, so the browse page must never serve a 6 MB phone photo.
"""

import io
import uuid

from PIL import Image, ImageOps

from app.database import UPLOAD_DIR

MAX_BYTES = 12 * 1024 * 1024
FULL_SIZE = (1400, 1400)
THUMB_SIZE = (640, 640)


class ImageError(ValueError):
    pass


def save_upload(raw: bytes) -> str:
    """Store a full-size and thumbnail JPEG; return the full-size filename."""
    if not raw:
        raise ImageError("Empty file.")
    if len(raw) > MAX_BYTES:
        raise ImageError("That photo is larger than 12 MB.")

    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as exc:  # Pillow raises a wide variety of decode errors
        raise ImageError("That file is not an image we can read.") from exc

    img = ImageOps.exif_transpose(img)  # honour the phone's rotation flag
    if img.mode != "RGB":
        img = img.convert("RGB")

    stem = uuid.uuid4().hex
    filename = f"{stem}.jpg"

    full = img.copy()
    full.thumbnail(FULL_SIZE, Image.LANCZOS)
    full.save(UPLOAD_DIR / filename, "JPEG", quality=82, optimize=True, progressive=True)

    thumb = img.copy()
    thumb.thumbnail(THUMB_SIZE, Image.LANCZOS)
    thumb.save(UPLOAD_DIR / f"{stem}_t.jpg", "JPEG", quality=72, optimize=True)

    return filename


def delete_photo_files(filename: str) -> None:
    stem = filename.rsplit(".", 1)[0]
    for name in (filename, f"{stem}_t.jpg"):
        (UPLOAD_DIR / name).unlink(missing_ok=True)
