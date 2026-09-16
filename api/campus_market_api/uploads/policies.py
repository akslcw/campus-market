"""Who may read the bytes of an upload.

DOMAIN_DESIGN.md section 12.2 fixes same-origin authenticated access as the
mechanism: the decision is made on the server, and there is no path that serves
these files as static assets. Signed URLs are explicitly out of scope for the
first release.

The caller must return the *same* response for "does not exist" and "not
allowed" so that probing ids cannot be used to discover which uploads exist.
"""

from __future__ import annotations

from django.contrib.auth.models import AnonymousUser

from .models import UploadKind


def can_read_upload(upload, user) -> bool:
    """Resolve read access for one upload."""
    if isinstance(user, AnonymousUser) or not user.is_authenticated:
        is_staff = False
        is_owner = False
    else:
        is_staff = bool(user.is_staff)
        is_owner = upload.owner_id == user.pk

    # Operators need access for audit; the audited scope is defined by the
    # ticket, which does not exist yet, so this is currently a blanket staff
    # read of evidence and prototypes the audit view (裁决 7, 契约 §Rules).
    if is_staff:
        return True

    # The uploader always sees their own file, including while unbound: a draft
    # that has not been saved yet has to be previewable.
    if is_owner:
        return True

    if upload.kind == UploadKind.LISTING:
        # Imported here rather than at module scope: listings depends on
        # uploads (ListingImage points at Upload), so a module-level import
        # would be circular.
        from campus_market_api.listings import visibility  # noqa: PLC0415

        if visibility.upload_is_on_public_listing(upload.pk):
            return True
        # A listing image that is also a conversation's cover snapshot stays
        # readable by that conversation's members even after the listing goes
        # private or its seller is deactivated (裁决 4: history-resource auth).
        return _is_conversation_cover_reader(upload.pk, user)

    if upload.kind == UploadKind.CHAT:
        # A chat attachment is readable only by its conversation's members -
        # resolved server side, never from a client-supplied path.
        return _is_chat_attachment_reader(upload.pk, user)

    # Evidence: operators only (handled above).
    return False


def _is_chat_attachment_reader(upload_id, user) -> bool:
    if getattr(user, "pk", None) is None:
        return False
    from campus_market_api.messaging.models import Message  # noqa: PLC0415

    return (
        Message.objects.filter(attachment_id=upload_id)
        .filter(conversation__members__user=user)
        .exists()
    )


def _is_conversation_cover_reader(upload_id, user) -> bool:
    if getattr(user, "pk", None) is None:
        return False
    from campus_market_api.messaging.models import Conversation  # noqa: PLC0415

    return (
        Conversation.objects.filter(cover_id=upload_id)
        .filter(members__user=user)
        .exists()
    )
