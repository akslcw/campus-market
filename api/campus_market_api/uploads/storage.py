"""Private file storage for uploads.

The storage root is ``settings.UPLOAD_ROOT``, which is deliberately **not**
``MEDIA_ROOT``. In development Django serves ``MEDIA_URL`` straight from
``MEDIA_ROOT`` whenever ``DEBUG`` is on; keeping uploads in a different tree
means there is no configuration mistake that can turn them into a public static
path. Every read goes through an authenticated view instead.

``url()`` is overridden to raise, because leaving ``base_url`` unset does not
achieve that on its own: ``FileSystemStorage`` falls back to
``settings.MEDIA_URL``, so ``url()`` would happily return a
``/media/...``-shaped path for a file that is not under ``MEDIA_ROOT``. That is
worse than an error - it looks like a valid public URL. Raising is what makes
``upload.file.url`` fail loudly instead of implying these bytes are servable.
"""

from __future__ import annotations

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateFileSystemStorage(FileSystemStorage):
    """A storage backend that cannot produce a URL."""

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("base_url", None)
        super().__init__(**kwargs)

    def url(self, name: str) -> str:
        raise ValueError(
            "Uploads are private. Read them through the authenticated content "
            "endpoint; there is no URL for a stored upload.",
        )


def get_private_storage() -> PrivateFileSystemStorage:
    """Return the private storage backend.

    Built per call rather than cached at import time so that tests can point
    ``UPLOAD_ROOT`` at a temporary directory with ``override_settings``.
    Constructing a ``FileSystemStorage`` is cheap; it holds no open handles.
    """
    return PrivateFileSystemStorage(location=settings.UPLOAD_ROOT)
