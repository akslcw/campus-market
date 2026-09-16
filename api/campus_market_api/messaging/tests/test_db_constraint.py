"""The composite FK stops a non-member sender at the database.

The service layer checks membership, but the domain design also requires the
database to refuse a message whose (conversation, sender) is not a membership
pair (DOMAIN_DESIGN §4.4, ``fk_messages_sender_is_member``). This asserts that
guard independently of any application logic.

``transaction=True`` is required: the constraint is ``DEFERRABLE INITIALLY
DEFERRED``, so it is checked at commit, which a TestCase's surrounding
transaction never reaches.
"""

from __future__ import annotations

import uuid

import pytest
from django.db import IntegrityError
from django.db import transaction

from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.messaging.models import Conversation
from campus_market_api.messaging.models import Message
from campus_market_api.messaging.tests.factories import make_conversation
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(scope="module", autouse=True)
def _reseed_site_after_module(django_db_blocker):
    """TransactionTestCase flushes every table; re-seed the Site for later modules."""
    yield
    from campus_market_api.conftest import seed_site

    with django_db_blocker.unblock():
        seed_site()


def test_a_non_member_sender_is_rejected_by_the_database():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    stranger = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)

    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(
            conversation=conversation,
            seq=conversation.next_seq,
            client_id=uuid.uuid4(),
            sender=stranger,
            body="intrusion",
        )

    assert not Message.objects.filter(conversation=conversation).exists()


def test_a_member_sender_is_allowed():
    seller = UserFactory(verified=True)
    buyer = UserFactory(verified=True)
    listing = make_on_sale_listing(seller)
    conversation = make_conversation(buyer, listing)

    Message.objects.create(
        conversation=conversation,
        seq=conversation.next_seq,
        client_id=uuid.uuid4(),
        sender=buyer,
        body="hello",
    )

    assert Message.objects.filter(conversation=conversation).count() == 1
    assert Conversation.objects.filter(pk=conversation.pk).exists()
