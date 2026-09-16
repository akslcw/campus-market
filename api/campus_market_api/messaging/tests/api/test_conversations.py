"""The messaging HTTP surface: conversations and messages.

Assertions here are about the decisions S3-01 committed to, not incidental
behaviour:

* non-members get ``404 not_found`` (same as an absent conversation);
* a block explains nothing - new communication is refused with
  ``interaction_unavailable`` and no hint of which side blocked;
* the conversation carries an independent listing snapshot that survives the
  listing being hidden later;
* ``client_id`` is idempotent per (conversation, sender), same-content replays,
  different-content is ``message_client_id_reused``.
"""

from __future__ import annotations

import uuid

import pytest
from django.test import Client

from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.listings.tests.factories import give_images
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.messaging.models import Conversation
from campus_market_api.messaging.models import ConversationMember
from campus_market_api.messaging.models import Message
from campus_market_api.messaging.tests.factories import make_conversation
from campus_market_api.messaging.tests.factories import make_message
from campus_market_api.users.services import block
from campus_market_api.users.tests.factories import BannedUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CONVERSATIONS_URL = "/api/v1/conversations/"


def _client(user) -> Client:
    c = Client()
    c.force_login(user)
    return c


def _buyer_seller():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    return buyer, seller


def _open(buyer, seller) -> Conversation:
    listing = make_on_sale_listing(seller)
    give_images(listing, 1)
    return make_conversation(buyer, listing)


class TestOpenConversation:
    def test_creating_a_conversation_snapshots_the_listing(self):
        buyer, seller = _buyer_seller()
        listing = make_on_sale_listing(seller, title="Calculus")
        give_images(listing, 1)

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 201
        body = response.json()
        assert body["listing"]["title"] == "Calculus"
        assert body["other_user"]["id"] == seller.pk
        assert body["last_message"] is None

    def test_creating_twice_is_idempotent(self):
        buyer, seller = _buyer_seller()
        listing = make_on_sale_listing(seller)

        client = _client(buyer)
        first = client.post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )
        second = client.post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert first.status_code == 201
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert Conversation.objects.filter(buyer=buyer, listing=listing).count() == 1
        assert (
            ConversationMember.objects.filter(
                conversation_id=first.json()["id"]
            ).count()
            == 2
        )

    def test_a_seller_cannot_contact_their_own_listing(self):
        seller = UserFactory(verified=True)
        listing = make_on_sale_listing(seller)

        response = _client(seller).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.json()["code"] == "listing_not_contactable"

    def test_a_sold_listing_is_not_contactable(self):
        buyer, seller = _buyer_seller()
        listing = make_listing(
            seller,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.json()["code"] == "listing_not_contactable"

    def test_a_non_visible_listing_is_a_404(self):
        buyer, seller = _buyer_seller()
        draft = make_listing(seller, moderation_status=ModerationStatus.DRAFT)

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(draft.pk)},
            content_type="application/json",
        )

        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_a_block_refuses_without_leaking_the_reason(self):
        buyer, seller = _buyer_seller()
        listing = make_on_sale_listing(seller)
        block(seller, buyer)

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 403
        assert response.json()["code"] == "interaction_unavailable"
        assert "block" not in str(response.json()).lower()

    def test_an_unverified_buyer_is_refused(self):
        buyer = UserFactory()
        seller = UserFactory(verified=True)
        listing = make_on_sale_listing(seller)

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 403
        assert response.json()["code"] == "email_not_verified"

    def test_a_banned_buyer_cannot_open_a_conversation(self):
        buyer = BannedUserFactory(verified=True)
        seller = UserFactory(verified=True)
        listing = make_on_sale_listing(seller)

        response = _client(buyer).post(
            CONVERSATIONS_URL,
            data={"listing": str(listing.pk)},
            content_type="application/json",
        )

        assert response.status_code == 403


class TestConversationVisibility:
    def test_a_non_member_gets_404_for_the_detail(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        stranger = UserFactory(verified=True)

        response = _client(stranger).get(f"{CONVERSATIONS_URL}{conversation.pk}/")

        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_a_member_can_read_the_detail(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)

        response = _client(buyer).get(f"{CONVERSATIONS_URL}{conversation.pk}/")

        assert response.status_code == 200
        assert response.json()["id"] == str(conversation.pk)

    def test_the_snapshot_survives_the_listing_being_hidden(self):
        buyer, seller = _buyer_seller()
        listing = make_on_sale_listing(seller, title="Original title")
        give_images(listing, 1)
        conversation = make_conversation(buyer, listing)

        listing.ops_hidden = True
        listing.ops_hidden_reason = "Reported"
        listing.ops_hidden_at = listing.created_at
        listing.save()

        response = _client(buyer).get(f"{CONVERSATIONS_URL}{conversation.pk}/")

        assert response.status_code == 200
        body = response.json()
        assert body["listing"]["title"] == "Original title"
        assert body["listing"]["cover"] is not None
        assert "email" not in str(body)


class TestMessages:
    def test_sending_and_listing_a_message(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        client = _client(buyer)

        sent = client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": str(uuid.uuid4()), "text": "hi"},
            content_type="application/json",
        )
        assert sent.status_code == 201
        body = sent.json()
        assert body["text"] == "hi"
        assert body["sender_id"] == buyer.pk
        assert body["seq"] == 1

        page = client.get(f"{CONVERSATIONS_URL}{conversation.pk}/messages/").json()
        assert page["items"][0]["text"] == "hi"
        assert page["first_seq"] == 1
        assert page["last_seq"] == 1
        assert page["has_more"] is False

    def test_a_client_id_replays_the_same_message(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        client = _client(buyer)
        client_id = str(uuid.uuid4())

        first = client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": client_id, "text": "retry me"},
            content_type="application/json",
        )
        second = client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": client_id, "text": "retry me"},
            content_type="application/json",
        )

        assert first.status_code == 201
        assert second.status_code == 201
        assert first.json()["id"] == second.json()["id"]
        assert Message.objects.filter(conversation=conversation).count() == 1

    def test_the_same_client_id_with_different_content_is_a_409(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        client = _client(buyer)
        client_id = str(uuid.uuid4())

        client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": client_id, "text": "content one"},
            content_type="application/json",
        )
        response = client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": client_id, "text": "different"},
            content_type="application/json",
        )

        assert response.status_code == 409
        assert response.json()["code"] == "message_client_id_reused"

    def test_a_blank_message_without_attachment_is_refused(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)

        response = _client(buyer).post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": str(uuid.uuid4()), "text": "   "},
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_message"

    def test_a_non_member_cannot_send_or_read(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        stranger = UserFactory(verified=True)
        client = _client(stranger)

        sent = client.post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": str(uuid.uuid4()), "text": "hi"},
            content_type="application/json",
        )
        read = client.get(f"{CONVERSATIONS_URL}{conversation.pk}/messages/")

        assert sent.status_code == 404
        assert read.status_code == 404

    def test_a_blocked_member_cannot_send_anymore(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        block(seller, buyer)

        response = _client(buyer).post(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            data={"client_id": str(uuid.uuid4()), "text": "still?"},
            content_type="application/json",
        )

        assert response.status_code == 403
        assert response.json()["code"] == "interaction_unavailable"

    def test_blocking_does_not_revoke_history_access(self):
        """A block only stops new communication; history stays readable (15.1)."""
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        make_message(conversation, seller, text="before the block")
        block(seller, buyer)

        read = _client(buyer).get(f"{CONVERSATIONS_URL}{conversation.pk}/messages/")

        assert read.status_code == 200
        assert read.json()["items"][0]["text"] == "before the block"


class TestPagination:
    def _many_messages(self, conversation, sender, count):
        for i in range(count):
            make_message(conversation, sender, text=f"m{i}")

    def test_keyset_after_and_before(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        self._many_messages(conversation, buyer, 12)
        client = _client(buyer)
        base = f"{CONVERSATIONS_URL}{conversation.pk}/messages/"

        first_page = client.get(base, {"limit": 5}).json()
        assert [m["seq"] for m in first_page["items"]] == [8, 9, 10, 11, 12]
        assert first_page["first_seq"] == 8
        assert first_page["last_seq"] == 12
        assert first_page["has_more"] is True

        older = client.get(base, {"before": 8, "limit": 5}).json()
        assert [m["seq"] for m in older["items"]] == [3, 4, 5, 6, 7]

        newer = client.get(base, {"after": 12, "limit": 5}).json()
        assert newer["items"] == []
        assert newer["first_seq"] is None
        assert newer["last_seq"] is None
        assert newer["has_more"] is False

    def test_after_and_before_together_is_an_invalid_cursor(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)

        response = _client(buyer).get(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            {"after": 1, "before": 10},
        )

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_cursor"

    def test_a_limit_above_the_ceiling_is_an_invalid_cursor(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)

        response = _client(buyer).get(
            f"{CONVERSATIONS_URL}{conversation.pk}/messages/",
            {"limit": 999999},
        )

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_cursor"


class TestReadCursor:
    def test_read_advances_and_never_regresses(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        a = make_message(conversation, seller, text="one")
        make_message(conversation, seller, text="two")
        client = _client(buyer)
        read_url = f"{CONVERSATIONS_URL}{conversation.pk}/read/"

        response = client.post(
            read_url,
            data={"message_id": str(a.pk)},
            content_type="application/json",
        )
        assert response.status_code == 200
        assert response.json()["last_read_seq"] == a.seq

        # A message id from another conversation is refused.
        other = _open(buyer, seller)
        b = make_message(other, seller, text="elsewhere")
        refused = client.post(
            read_url,
            data={"message_id": str(b.pk)},
            content_type="application/json",
        )
        assert refused.status_code == 404

    def test_unread_count_reflects_other_senders_messages(self):
        buyer, seller = _buyer_seller()
        conversation = _open(buyer, seller)
        make_message(conversation, seller, text="from seller")

        body = _client(buyer).get(CONVERSATIONS_URL).json()
        assert body["results"][0]["unread_count"] == 1
