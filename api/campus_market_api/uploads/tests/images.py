"""Image fixtures built in memory.

Not a ``test_*`` module: pytest must not try to collect it. Everything here
produces real encoded bytes, because the upload path's whole job is to distrust
what a client says and read the actual pixels - a fake ``File`` wrapping a
string would test nothing.
"""

from __future__ import annotations

from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

# A value that survives neither the re-encode nor PIL's metadata handling, so
# its absence from the stored bytes is proof the metadata was dropped.
EXIF_MARKER = "CampusMarketSecretMake"

# EXIF tag ids used below.
_TAG_MAKE = 0x010F
_TAG_ORIENTATION = 0x0112

# Orientation 6 means "rotate 90° clockwise for display".
ORIENTATION_ROTATE_90 = 6


def png_bytes(size: tuple[int, int] = (40, 30), colour: str = "red") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_bytes(size: tuple[int, int] = (40, 30), colour: str = "blue") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="JPEG")
    return buffer.getvalue()


def webp_bytes(size: tuple[int, int] = (40, 30), colour: str = "green") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="WEBP")
    return buffer.getvalue()


def gif_bytes(size: tuple[int, int] = (40, 30)) -> bytes:
    """A perfectly valid image in a format the project does not accept."""
    buffer = BytesIO()
    Image.new("P", size).save(buffer, format="GIF")
    return buffer.getvalue()


def jpeg_with_exif(
    size: tuple[int, int] = (40, 30),
    *,
    orientation: int | None = None,
) -> bytes:
    """JPEG carrying EXIF metadata, optionally with an orientation tag.

    ``Make`` is set to a searchable ASCII value so a test can assert the string
    is absent from the stored bytes - a stronger claim than checking the parsed
    tags, because it also catches metadata smuggled outside the EXIF block.
    """
    image = Image.new("RGB", size, "white")
    exif = image.getexif()
    exif[_TAG_MAKE] = EXIF_MARKER
    if orientation is not None:
        exif[_TAG_ORIENTATION] = orientation
    buffer = BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())
    return buffer.getvalue()


def upload_file(
    data: bytes,
    *,
    name: str = "photo.png",
    content_type: str = "image/png",
) -> SimpleUploadedFile:
    """A ``SimpleUploadedFile``, which is what DRF's parser hands the view."""
    return SimpleUploadedFile(name, data, content_type=content_type)


def decoded(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image
