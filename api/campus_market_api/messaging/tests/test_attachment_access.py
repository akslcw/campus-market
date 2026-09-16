"""Private chat attachments and conversation covers are authorised by membership.

Two kinds of upload leave the public-listing path and must still be readable to
exactly the right people (DOMAIN_DESIGN §12.2, PHASE3_DECISIONS §4):

* a CHAT attachment: readable only by its conversation's members;
* a conversation cover (a listing image snapshotted at creation): readable by
  the conversation's members even after the listing is hidden.

For everyone else the answer is the same ``404`` as a missing id.
"""

from __future__ import annotations

import uuid

import pytest
from django.test import Client

from campus_market_api.listings.tests.factories import give_images
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.messaging.models import Message
from campus_market_api.messaging.tests.factories import make_conversation
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.tests.factories import make_upload
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _client(user) -> Client:
    c = Client()
    c.force_login(user)
    return c


def _content_url(upload_id) -> str:
    return f"/api/v1/uploads/{upload_id}/content/"


def test_chat_attachment_is_readable_by_members_only():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    stranger = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    give_images(listing, 1)
    conversation = make_conversation(buyer, listing)

    upload = make_upload(buyer, kind=UploadKind.CHAT)

    from campus_market_api.messaging import services

    services.send_message(
        conversation=conversation,
        sender=buyer,
        client_id=uuid.uuid4(),
        text="with a picture",
        attachment_id=upload.pk,
    )
    message = Message.objects.get(conversation=conversation)

    assert _client(buyer).get(_content_url(message.attachment_id)).status_code == 200
    assert _client(seller).get(_content_url(message.attachment_id)).status_code == 200
    assert _client(stranger).get(_content_url(message.attachment_id)).status_code == 404


def test_conversation_cover_is_readable_after_the_listing_is_hidden():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    stranger = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    uploads = give_images(listing, 1)
    conversation = make_conversation(buyer, listing)

    # Hide the listing: its image is no longer on a public listing.
    listing.ops_hidden = True
    listing.ops_hidden_reason = "Reported"
    listing.ops_hidden_at = listing.created_at
    listing.save()

    assert conversation.cover_id == uploads[0].upload_id
    assert _client(buyer).get(_content_url(conversation.cover_id)).status_code == 200
    assert _client(seller).get(_content_url(conversation.cover_id)).status_code == 200
    assert _client(stranger).get(_content_url(conversation.cover_id)).status_code == 404


def test_a_chat_attachment_cannot_be_reused_across_messages():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)
    upload = make_upload(buyer, kind=UploadKind.CHAT)

    from campus_market_api.messaging import services

    services.send_message(
        conversation=conversation,
        sender=buyer,
        client_id=uuid.uuid4(),
        text="first",
        attachment_id=upload.pk,
    )

    response = _client(buyer).post(
        f"/api/v1/conversations/{conversation.pk}/messages/",
        data={
            "client_id": str(uuid.uuid4()),
            "text": "reuse",
            "attachment": str(upload.pk),
        },
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_attachment"
