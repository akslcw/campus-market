"""The upload HTTP surface.

Two things here are security properties rather than conveniences, and both are
asserted as such:

* the content endpoint answers identically for "not yours", "does not exist"
  and "not readable", so probing ids cannot be used to learn which uploads
  exist; and
* the rejection reason survives into the error envelope's ``code``, because a
  client that can only read prose cannot decide what to do differently.
"""

from __future__ import annotations

import uuid

import pytest
from django.test import override_settings
from django.urls import reverse

from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.services import create_upload
from campus_market_api.uploads.tests import images
from campus_market_api.users.models import UserState
from campus_market_api.users.tests.factories import BannedUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

LIST_URL = "/api/v1/uploads/"


def _content_url(upload_id) -> str:
    return reverse("api_v1:uploads:upload-content", kwargs={"pk": upload_id})


def _make_upload(owner, *, kind: str = UploadKind.LISTING) -> Upload:
    return create_upload(
        owner=owner,
        kind=kind,
        uploaded_file=images.upload_file(images.png_bytes()),
    )


def _post(client, *, data: bytes | None = None, **extra):
    payload = {"file": images.upload_file(data or images.png_bytes())}
    payload.update(extra)
    return client.post(LIST_URL, data=payload, format="multipart")


class TestCreate:
    def test_a_verified_active_user_can_upload(self, auth_client, verified_user):
        response = _post(auth_client, kind=UploadKind.LISTING)

        assert response.status_code == 201, response.content
        body = response.json()
        assert body["kind"] == "LISTING"
        assert body["mime"] == "image/png"
        assert body["width"] == 40
        assert body["height"] == 30
        assert Upload.objects.filter(owner=verified_user).count() == 1

    def test_the_response_does_not_describe_the_storage_layout(
        self,
        auth_client,
    ):
        body = _post(auth_client, kind=UploadKind.LISTING).json()

        # The client addresses an upload by id; how it is stored on disk is not
        # its business and must not leak.
        assert set(body) == {
            "id",
            "kind",
            "mime",
            "bytes",
            "width",
            "height",
            "created_at",
        }

    def test_an_anonymous_caller_cannot_upload(self, client):
        assert _post(client, kind=UploadKind.LISTING).status_code == 403

    def test_an_unverified_user_cannot_upload(self, unverified_client):
        response = _post(unverified_client, kind=UploadKind.LISTING)

        assert response.status_code == 403
        assert response.json()["code"] == "email_not_verified"

    def test_a_banned_user_cannot_upload(self, client):
        # Verified, so that being banned is the *only* failing gate - otherwise
        # the unverified leg answers first and this would pass for the wrong
        # reason.
        banned = BannedUserFactory(verified=True)
        assert banned.state == UserState.BANNED
        client.force_login(banned)

        response = _post(client, kind=UploadKind.LISTING)

        assert response.status_code == 403
        assert response.json()["code"] == "account_not_active"

    def test_an_unverified_banned_user_is_reported_as_unverified(self, client):
        """The two gates report themselves in a fixed order.

        Documented rather than incidental: the verification leg is checked
        first, so an account that is both unverified and banned is told to
        confirm its address. That is the more actionable message, and the ban
        still blocks everything afterwards.
        """
        client.force_login(BannedUserFactory())
        response = _post(client, kind=UploadKind.LISTING)

        assert response.status_code == 403
        assert response.json()["code"] == "email_not_verified"

    def test_an_unknown_kind_is_a_validation_error(self, auth_client):
        response = _post(auth_client, kind="NOT_A_KIND")
        assert response.status_code == 400

    def test_a_missing_file_is_a_validation_error(self, auth_client):
        response = auth_client.post(LIST_URL, data={}, format="multipart")
        assert response.status_code == 400
        assert "file" in response.json()["fields"]


class TestRejectionReasonsSurvive:
    """The envelope's ``code`` must name the reason, not say ``api_error``."""

    def test_an_oversized_file_reports_its_own_code(self, auth_client):
        with override_settings(UPLOAD_MAX_BYTES=256):
            response = _post(
                auth_client,
                data=images.png_bytes((200, 200)),
                kind=UploadKind.LISTING,
            )

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == "upload_too_large"
        assert body["detail"]

    def test_a_non_image_reports_its_own_code(self, auth_client):
        response = _post(
            auth_client,
            data=b"definitely not an image",
            kind=UploadKind.LISTING,
        )
        assert response.status_code == 400
        assert response.json()["code"] == "corrupt_image"

    def test_a_disallowed_format_reports_its_own_code(self, auth_client):
        response = _post(
            auth_client,
            data=images.gif_bytes(),
            kind=UploadKind.LISTING,
        )
        assert response.status_code == 400
        assert response.json()["code"] == "unsupported_image"

    def test_the_reason_is_not_the_message_text(self, auth_client):
        """Guards the mechanism, not just the outcome.

        If ``_code_for`` ever falls back to the class mapping again, the code
        becomes ``api_error`` while the detail still reads correctly - so
        asserting the code is a different check from asserting the message.
        """
        response = _post(
            auth_client,
            data=b"definitely not an image",
            kind=UploadKind.LISTING,
        )
        assert response.json()["code"] != "api_error"

    def test_a_rejected_upload_stores_nothing(self, auth_client, verified_user):
        _post(auth_client, data=b"junk", kind=UploadKind.LISTING)
        assert Upload.objects.count() == 0


class TestThereIsNoListingEndpoint:
    def test_uploads_cannot_be_enumerated(self, auth_client, verified_user):
        """Deliberate: listing them would expose other people's unbound files.

        The uploader reaches their own files by id (the one they were just
        handed); nobody needs a directory of everyone else's drafts.
        """
        _make_upload(verified_user)
        assert auth_client.get(LIST_URL).status_code == 405


class TestContentAccess:
    def test_the_owner_can_read_their_own_upload(self, auth_client, verified_user):
        upload = _make_upload(verified_user)

        response = auth_client.get(_content_url(upload.pk))

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert response["Cache-Control"] == "private, max-age=300"
        assert b"".join(response.streaming_content) == _read(upload)

    def test_an_operator_can_read_it_for_audit(self, staff_client, verified_user):
        upload = _make_upload(verified_user)
        assert staff_client.get(_content_url(upload.pk)).status_code == 200

    def test_a_stranger_cannot_read_a_listing_upload(self, client, verified_user):
        upload = _make_upload(verified_user)
        client.force_login(UserFactory())

        assert client.get(_content_url(upload.pk)).status_code == 404

    def test_an_anonymous_caller_cannot_read_it(self, client, verified_user):
        upload = _make_upload(verified_user)
        assert client.get(_content_url(upload.pk)).status_code == 404

    def test_a_chat_upload_is_not_readable_by_other_users(self, client, verified_user):
        upload = _make_upload(verified_user, kind=UploadKind.CHAT)
        client.force_login(UserFactory())

        assert client.get(_content_url(upload.pk)).status_code == 404

    def test_an_evidence_upload_is_operator_only(self, client, verified_user):
        upload = _make_upload(verified_user, kind=UploadKind.EVIDENCE)
        client.force_login(UserFactory())

        assert client.get(_content_url(upload.pk)).status_code == 404

    def test_an_unbound_upload_is_not_readable_by_others(self, client, verified_user):
        """A file uploaded but not yet attached to anything is still private."""
        upload = _make_upload(verified_user)
        assert upload.status == UploadStatus.UNBOUND

        client.force_login(UserFactory())
        assert client.get(_content_url(upload.pk)).status_code == 404

    def test_a_stranger_cannot_distinguish_forbidden_from_missing(
        self,
        client,
        verified_user,
    ):
        """The two responses must be identical.

        If "not allowed" were a 403 and "no such upload" a 404, an authenticated
        prober could walk the id space and learn which uploads exist.
        """
        upload = _make_upload(verified_user)
        client.force_login(UserFactory())

        forbidden = client.get(_content_url(upload.pk))
        missing = client.get(_content_url(uuid.uuid4()))

        assert forbidden.status_code == missing.status_code == 404
        assert forbidden.json() == missing.json()

    def test_a_malformed_id_is_a_404_not_a_500(self, client, verified_user):
        client.force_login(verified_user)
        assert client.get(_content_url("not-a-uuid")).status_code == 404

    def test_a_row_whose_file_vanished_is_a_404(self, auth_client, verified_user):
        """Defensive: a missing blob must not become a 500."""
        upload = _make_upload(verified_user)
        from campus_market_api.uploads.services import delete_upload_file

        delete_upload_file(upload)

        assert auth_client.get(_content_url(upload.pk)).status_code == 404


def _read(upload: Upload) -> bytes:
    from campus_market_api.uploads.storage import get_private_storage

    with get_private_storage().open(upload.storage_key, "rb") as handle:
        return handle.read()
