"""Accepting an upload: validate, re-encode, store, record.

What the server does *not* do is trust anything the client said. The declared
content type, the file name and the extension are all ignored; the bytes are
decoded with Pillow and the format is whatever the decoder actually produced.
The stored file is a re-encode of the decoded pixels, which is what strips
EXIF (including GPS coordinates) and any appended payload.
"""

from __future__ import annotations

import hashlib
import uuid
import warnings
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from PIL import Image
from PIL import ImageOps
from PIL import UnidentifiedImageError

from .models import Upload
from .models import UploadKind
from .models import UploadStatus
from .storage import get_private_storage

_EXTENSION_BY_FORMAT = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}

_SAVE_KWARGS = {
    "JPEG": {"quality": 85, "optimize": True, "progressive": True},
    "PNG": {"optimize": True},
    "WEBP": {"quality": 85, "method": 4},
}


class UploadRejected(Exception):  # noqa: N818 - the domain's word, not an error
    """The received file cannot be accepted.

    ``code`` is a stable machine-readable reason; ``detail`` is safe to return
    to the client (it never echoes the file name or the decoder's internals).
    """

    code = "invalid_upload"
    detail = "The uploaded file could not be accepted."

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.detail)
        if detail:
            self.detail = detail


class UploadTooLarge(UploadRejected):
    code = "upload_too_large"
    detail = "The uploaded file is too large."


class UnsupportedImage(UploadRejected):
    code = "unsupported_image"
    detail = "Only JPEG, PNG and WebP images are accepted."


class CorruptImage(UploadRejected):
    code = "corrupt_image"
    detail = "The uploaded file is not a readable image."


class ImageTooManyPixels(UploadRejected):
    code = "image_too_large"
    detail = "The image has too many pixels to process."


def _read_bounded(uploaded_file) -> bytes:
    """Read at most ``UPLOAD_MAX_BYTES`` bytes, then refuse.

    Reading with a cap rather than checking ``content_length`` first matters
    because the declared length is attacker-controlled and a missing or lying
    length must not let a huge body through.
    """
    limit = settings.UPLOAD_MAX_BYTES
    chunks: list[bytes] = []
    total = 0
    for chunk in uploaded_file.chunks():
        total += len(chunk)
        if total > limit:
            raise UploadTooLarge(
                f"The uploaded file exceeds the {limit} byte limit.",
            )
        chunks.append(chunk)
    if total == 0:
        raise UploadRejected("The uploaded file is empty.")
    return b"".join(chunks)


def _decode(data: bytes) -> Image.Image:
    # Set (and not just read) on every call, so a test that lowers the cap via
    # override_settings actually changes behaviour rather than Pillow keeping a
    # value captured at import time.
    Image.MAX_IMAGE_PIXELS = settings.UPLOAD_MAX_IMAGE_PIXELS
    try:
        # Pillow only warns (at one times the cap) before it errors (at two
        # times). Promoting the warning to an exception makes the stated limit
        # the real limit.
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # verify() checks structural integrity but leaves the object
            # unusable, so the image is opened twice: once to validate, once to
            # work with.
            probe = Image.open(BytesIO(data))
            probe.verify()
            image = Image.open(BytesIO(data))
            image.load()
    except UnidentifiedImageError as exc:
        raise CorruptImage from exc
    except Image.DecompressionBombError as exc:
        raise ImageTooManyPixels from exc
    except Image.DecompressionBombWarning as exc:
        raise ImageTooManyPixels from exc
    except (OSError, ValueError) as exc:
        # Truncated files, unsupported variants, invalid headers.
        raise CorruptImage from exc

    if image.format not in settings.UPLOAD_ALLOWED_IMAGE_FORMATS:
        allowed = ", ".join(settings.UPLOAD_ALLOWED_IMAGE_FORMATS)
        raise UnsupportedImage(f"Only {allowed} images are accepted.")
    if image.width * image.height > settings.UPLOAD_MAX_IMAGE_PIXELS:
        raise ImageTooManyPixels
    return image


def _normalise(image: Image.Image, image_format: str) -> Image.Image:
    """Apply orientation, bound the size, and pick a storable colour mode."""
    # exif_transpose bakes the EXIF orientation into the pixels and drops the
    # tag. Without it a photo taken in portrait is displayed sideways once the
    # metadata is gone.
    image = ImageOps.exif_transpose(image)

    max_edge = settings.UPLOAD_MAX_EDGE
    if max(image.size) > max_edge:
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    has_alpha = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )
    if image_format == "JPEG":
        # JPEG has no alpha channel; composite onto white so transparent areas
        # do not turn black.
        if has_alpha:
            rgba = image.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, (255, 255, 255))
            canvas.paste(rgba, mask=rgba.split()[-1])
            return canvas
        return image.convert("RGB")
    if has_alpha:
        return image.convert("RGBA")
    return image.convert("RGB")


def _encode(image: Image.Image, image_format: str) -> bytes:
    buffer = BytesIO()
    # No exif=, icc_profile= or pnginfo= argument is passed: the re-encode
    # keeps the pixels and nothing else.
    image.save(buffer, format=image_format, **_SAVE_KWARGS[image_format])
    return buffer.getvalue()


def create_upload(*, owner, kind: str, uploaded_file) -> Upload:
    """Validate, re-encode and store one image, then record it.

    The file is written before the row, and removed again if the row cannot be
    created, so a failure here does not leave a stored file that no row refers
    to. The reverse (a row with no file) cannot happen: the row is only created
    after the write returns.
    """
    if kind not in UploadKind.values:
        raise UploadRejected("Unknown upload kind.")

    raw = _read_bounded(uploaded_file)
    image = _decode(raw)
    image_format = image.format or ""
    normalised = _normalise(image, image_format)
    data = _encode(normalised, image_format)

    storage = get_private_storage()
    extension = _EXTENSION_BY_FORMAT[image_format]
    storage_key = storage.save(
        f"{owner.pk}/{uuid.uuid4().hex}.{extension}",
        ContentFile(data),
    )

    try:
        with transaction.atomic():
            return Upload.objects.create(
                owner=owner,
                kind=kind,
                status=UploadStatus.UNBOUND,
                storage_key=storage_key,
                mime=Image.MIME[image_format],
                bytes=len(data),
                width=normalised.width,
                height=normalised.height,
                sha256=hashlib.sha256(data).hexdigest(),
            )
    except Exception:
        storage.delete(storage_key)
        raise


def release_upload(upload: Upload) -> None:
    """Mark an upload as orphaned, unless something still references it.

    The reference check is repeated here rather than trusted from the caller
    because a binding transaction may have committed in between; see
    ``count_upload_references``.
    """
    from .references import count_upload_references  # noqa: PLC0415

    if count_upload_references(upload.pk) > 0:
        return
    upload.status = UploadStatus.ORPHAN
    upload.orphaned_at = timezone.now()
    upload.save(update_fields=["status", "orphaned_at"])


def delete_upload_file(upload: Upload) -> None:
    """Remove the stored bytes. Safe to call when the file is already gone."""
    get_private_storage().delete(upload.storage_key)
