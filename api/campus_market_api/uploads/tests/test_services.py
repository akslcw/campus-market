"""``create_upload``: what the server decides versus what the client claims.

The theme running through this module is that nothing the caller asserts about
the file is believed - not the content type, not the file name, not the
extension. The bytes are decoded, the pixels are re-encoded, and the format is
whatever the decoder actually found.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from django.core.files.storage import FileSystemStorage
from django.test import override_settings

from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.services import CorruptImage
from campus_market_api.uploads.services import ImageTooManyPixels
from campus_market_api.uploads.services import UnsupportedImage
from campus_market_api.uploads.services import UploadRejected
from campus_market_api.uploads.services import UploadTooLarge
from campus_market_api.uploads.services import create_upload
from campus_market_api.uploads.services import get_private_storage
from campus_market_api.uploads.tests import images

pytestmark = pytest.mark.django_db


def _stored(count: int) -> list[Path]:
    """Every file currently in the private storage root."""
    found = [
        path
        for path in Path(get_private_storage().location).rglob("*")
        if path.is_file()
    ]
    assert len(found) == count, f"expected {count} stored files, found {found}"
    return found


def _read(upload: Upload) -> bytes:
    with get_private_storage().open(upload.storage_key, "rb") as handle:
        return handle.read()


class TestWhatTheServerDecides:
    def test_the_declared_content_type_is_ignored(self, verified_user):
        """A PNG posted as ``image/jpeg`` is stored as a PNG.

        Trusting the declared type is how a content-type mismatch ends up being
        served back to a browser under the wrong type.
        """
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(
                images.png_bytes(),
                name="actually-a-jpeg.jpg",
                content_type="image/jpeg",
            ),
        )

        assert upload.mime == "image/png"
        assert upload.storage_key.endswith(".png")
        assert images.decoded(_read(upload)).format == "PNG"

    def test_a_webp_is_accepted_as_webp(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(
                images.webp_bytes(),
                name="x.webp",
                content_type="image/webp",
            ),
        )
        assert upload.mime == "image/webp"
        assert upload.storage_key.endswith(".webp")

    def test_the_recorded_size_is_of_the_stored_bytes_not_the_upload(
        self,
        verified_user,
    ):
        raw = images.png_bytes()
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(raw),
        )

        stored = _read(upload)
        # The upload is re-encoded, so the two lengths generally differ; what
        # must hold is that the row describes the bytes actually on disk.
        assert upload.bytes == len(stored)
        assert upload.sha256 == hashlib.sha256(stored).hexdigest()

    def test_dimensions_describe_the_stored_image(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes((120, 80))),
        )
        assert (upload.width, upload.height) == (120, 80)
        assert (images.decoded(_read(upload)).size) == (120, 80)

    def test_a_new_upload_is_unbound(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes()),
        )
        assert upload.status == UploadStatus.UNBOUND
        assert upload.bound_at is None
        assert upload.orphaned_at is None


class TestMetadataIsStripped:
    def test_exif_is_not_present_in_the_stored_bytes(self, verified_user):
        """EXIF carries GPS coordinates, so it must not survive.

        Asserted against the raw bytes rather than only the parsed tags: the
        marker string appears nowhere in the stored file, which also rules out
        metadata appended outside the EXIF block.
        """
        raw = images.jpeg_with_exif()
        assert images.EXIF_MARKER.encode() in raw, "fixture is not carrying EXIF"

        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(
                raw,
                name="p.jpg",
                content_type="image/jpeg",
            ),
        )

        stored = _read(upload)
        assert images.EXIF_MARKER.encode() not in stored
        assert not dict(images.decoded(stored).getexif())

    def test_an_appended_payload_is_not_preserved(self, verified_user):
        """Bytes after the image data must not be carried over.

        This is the shape of a polyglot file - a valid image with something else
        stuck on the end - and the re-encode is what removes it.
        """
        trailer = b"<?php system($_GET['c']); ?>"
        raw = images.jpeg_bytes() + trailer

        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(
                raw,
                name="p.jpg",
                content_type="image/jpeg",
            ),
        )

        assert trailer not in _read(upload)

    def test_exif_orientation_is_baked_into_the_pixels(self, verified_user):
        """A portrait photo must not end up sideways once the tag is gone.

        Orientation 6 means "rotate 90° for display", so the stored image has to
        swap its edges - otherwise dropping the tag would silently rotate it.
        """
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(
                images.jpeg_with_exif(
                    (40, 30),
                    orientation=images.ORIENTATION_ROTATE_90,
                ),
                name="p.jpg",
                content_type="image/jpeg",
            ),
        )

        assert (upload.width, upload.height) == (30, 40)


class TestNormalisation:
    @override_settings(UPLOAD_MAX_EDGE=64)
    def test_an_oversized_image_is_scaled_down(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes((400, 200))),
        )
        assert max(upload.width, upload.height) == 64

    @override_settings(UPLOAD_MAX_EDGE=64)
    def test_scaling_preserves_the_aspect_ratio(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes((400, 200))),
        )
        # 2:1 in, 2:1 out (within rounding), so the picture is not distorted.
        assert (upload.width, upload.height) == (64, 32)

    @override_settings(UPLOAD_MAX_EDGE=64)
    def test_an_image_within_the_limit_is_left_at_its_size(self, verified_user):
        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes((64, 48))),
        )
        assert (upload.width, upload.height) == (64, 48)

    def test_alpha_survives_a_png(self, verified_user):
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGBA", (30, 30), (255, 0, 0, 128)).save(buffer, format="PNG")

        upload = create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(buffer.getvalue()),
        )
        assert images.decoded(_read(upload)).mode in ("RGBA", "LA", "P")


class TestRefusals:
    def test_a_file_over_the_byte_limit_is_refused(self, verified_user):
        with (
            override_settings(UPLOAD_MAX_BYTES=256),
            pytest.raises(UploadTooLarge) as caught,
        ):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(images.png_bytes((200, 200))),
            )
        assert caught.value.code == "upload_too_large"

    def test_an_empty_file_is_refused(self, verified_user):
        with pytest.raises(UploadRejected):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(b"", name="empty.png"),
            )

    def test_a_non_image_is_refused_even_with_an_image_extension(self, verified_user):
        with pytest.raises(CorruptImage):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(
                    b"this is not an image at all",
                    name="payload.png",
                    content_type="image/png",
                ),
            )

    def test_a_truncated_image_is_refused(self, verified_user):
        truncated = images.png_bytes()[:20]
        with pytest.raises(UploadRejected):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(truncated, name="cut.png"),
            )

    def test_a_valid_image_in_a_disallowed_format_is_refused(self, verified_user):
        """A GIF is a real image; it is the format policy that rejects it.

        Kept distinct from the corrupt case so the two failure modes stay
        distinguishable in the response code a client sees.
        """
        with pytest.raises(UnsupportedImage) as caught:
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(
                    images.gif_bytes(),
                    name="anim.gif",
                    content_type="image/gif",
                ),
            )
        assert caught.value.code == "unsupported_image"

    def test_an_image_with_too_many_pixels_is_refused(self, verified_user):
        """The pixel cap is separate from the byte cap on purpose.

        A small file can decode to an enormous canvas, which is the shape of a
        decompression bomb: cheap to send, expensive to decode.
        """
        with (
            override_settings(UPLOAD_MAX_IMAGE_PIXELS=100),
            pytest.raises(ImageTooManyPixels) as caught,
        ):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(images.png_bytes((200, 200))),
            )
        assert caught.value.code == "image_too_large"

    def test_an_unknown_kind_is_refused(self, verified_user):
        with pytest.raises(UploadRejected):
            create_upload(
                owner=verified_user,
                kind="NOT_A_KIND",
                uploaded_file=images.upload_file(images.png_bytes()),
            )


class TestNothingIsLeftBehind:
    def test_a_rejected_upload_stores_no_file(self, verified_user):
        with pytest.raises(UploadRejected):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(b"junk", name="j.png"),
            )
        _stored(0)
        assert Upload.objects.count() == 0

    def test_a_failure_while_recording_the_row_removes_the_file(
        self,
        verified_user,
        monkeypatch,
    ):
        """Exercises the compensating delete.

        The file is written before the row, so a row-creation failure would
        otherwise leave bytes on disk that nothing refers to and no sweep would
        ever look at (the sweep works from rows).
        """
        from campus_market_api.uploads.services import Upload as ServiceUpload

        def boom(*args, **kwargs):
            raise RuntimeError("row creation failed")

        monkeypatch.setattr(ServiceUpload.objects, "create", boom)

        with pytest.raises(RuntimeError):
            create_upload(
                owner=verified_user,
                kind=UploadKind.LISTING,
                uploaded_file=images.upload_file(images.png_bytes()),
            )

        _stored(0)
        assert Upload.objects.count() == 0

    def test_a_successful_upload_stores_exactly_one_file(self, verified_user):
        create_upload(
            owner=verified_user,
            kind=UploadKind.LISTING,
            uploaded_file=images.upload_file(images.png_bytes()),
        )
        stored = _stored(1)
        # Stored under the owner's id, so the layout on disk is auditable and a
        # per-owner export is a directory walk rather than a join.
        assert stored[0].parts[-2] == str(verified_user.pk)


class TestPrivateStorage:
    def test_the_storage_cannot_produce_a_url(self):
        """``url()`` must raise rather than hand back a public-looking path.

        ``UPLOAD_ROOT`` is deliberately not ``MEDIA_ROOT``, but that alone is
        not enough: ``FileSystemStorage.base_url`` falls back to
        ``settings.MEDIA_URL`` even when constructed with ``base_url=None``, so
        ``url()`` would return a ``/media/...`` path for a file that is not
        under ``MEDIA_ROOT``. That is worse than an exception, because it looks
        valid. The override is what makes the mistake loud.
        """
        storage = get_private_storage()

        assert isinstance(storage, FileSystemStorage)
        # Matched on rather than merely typed: ``ValueError`` alone would also
        # be raised by a typo in the call, and the message is what tells the two
        # apart. It is this project's own subclass doing the refusing - Django's
        # ``FileSystemStorage`` would have answered with a ``/media/...`` URL
        # rather than raising, which is the whole reason the subclass exists.
        with pytest.raises(ValueError, match="Uploads are private"):
            storage.url("anything.png")

    def test_the_storage_root_is_not_the_media_root(self, settings):
        assert str(settings.UPLOAD_ROOT) != str(settings.MEDIA_ROOT)
