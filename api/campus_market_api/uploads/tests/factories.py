"""Builders for stored uploads.

Kept beside the tests rather than in the app, because ``create_upload`` is the
production entry point and a "factory" that bypassed it would produce rows whose
file, size and hash disagree - the opposite of what a test should start from.
"""

from __future__ import annotations

from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.services import create_upload
from campus_market_api.uploads.tests import images


def make_upload(
    owner,
    *,
    kind: str = UploadKind.LISTING,
    size: tuple[int, int] = (40, 30),
    data: bytes | None = None,
) -> Upload:
    """One real upload, created through the production path."""
    return create_upload(
        owner=owner,
        kind=kind,
        uploaded_file=images.upload_file(data or images.png_bytes(size)),
    )
