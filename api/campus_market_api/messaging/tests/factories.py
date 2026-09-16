"""Builders for messaging tests.

Conversations and messages are built through the production services rather
than raw ``objects.create``, because a conversation must carry its snapshot and
membership, and a message must allocate a ``seq`` under the conversation lock.
"""

from __future__ import annotations

from campus_market_api.messaging import services


def make_conversation(buyer, listing):
    return services.open_conversation(buyer=buyer, listing_id=listing.pk)[0]


def make_message(
    conversation, sender, *, client_id=None, text="hello", attachment=None
):
    import uuid

    return services.send_message(
        conversation=conversation,
        sender=sender,
        client_id=client_id or uuid.uuid4(),
        text=text,
        attachment_id=attachment,
    )
