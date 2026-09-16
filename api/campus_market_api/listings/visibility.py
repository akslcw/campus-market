"""The single definition of "can this be seen".

DOMAIN_DESIGN.md sections 4.2, 5.3. Every read path in the project goes through
the functions here rather than writing its own filter. Three reads of the same
rule is how a rule drifts: one of the three ends up missing the seller-state
clause, or the ``ops_hidden`` clause, and a listing that an operator hid
reappears in exactly one screen.

The three audiences are *constructed separately* and never merged from a
client-supplied parameter (契约 §Rules, AC-03):

* ``public_listings()`` - what anyone, signed in or not, may browse.
* ``owned_listings(user)`` - the seller's own rows, at any state.
* ``moderation_listings()`` - every row, for operators.

Note the deliberate asymmetry: the public filter is the *narrow* one, and the
broader querysets are built by adding to it, never by subtracting from a
permissive default.
"""

from __future__ import annotations

from django.db.models import Q

from .models import Listing
from .models import ModerationStatus
from .models import SaleStatus

# Sale statuses a listing can be read at when it is public.
PUBLIC_SALE_STATUSES = (
    SaleStatus.ON_SALE,
    SaleStatus.RESERVED,
    SaleStatus.SOLD,
)

# The subset that appears in the default browse list. SOLD is readable through
# a direct link, a favourite or a seller filter, but is not offered as
# something to browse for (返工 9).
BROWSABLE_SALE_STATUSES = (
    SaleStatus.ON_SALE,
    SaleStatus.RESERVED,
)


def publicly_visible_q(prefix: str = "") -> Q:
    """``publicly_visible`` as a queryset predicate.

    ``prefix`` lets a model that reaches a listing through a relation (for
    example ``ListingImage``) reuse the same predicate instead of re-deriving
    it, which is the drift this module exists to prevent.
    """
    return Q(
        **{
            f"{prefix}moderation_status": ModerationStatus.APPROVED,
            f"{prefix}ops_hidden": False,
            f"{prefix}sale_status__in": PUBLIC_SALE_STATUSES,
            f"{prefix}seller__state": "ACTIVE",
        },
    )


def publicly_visible(listing: Listing) -> bool:
    """``publicly_visible(l)`` for one in-memory row.

    Reads the fields it needs rather than re-querying, so it is usable on a
    row already locked inside a transaction. The caller is responsible for
    having loaded ``seller``.
    """
    return (
        listing.moderation_status == ModerationStatus.APPROVED
        and not listing.ops_hidden
        and listing.sale_status in PUBLIC_SALE_STATUSES
        and listing.seller.state == "ACTIVE"
    )


def public_listings():
    """Everything any visitor may read."""
    return Listing.objects.filter(publicly_visible_q())


def browsable_listings():
    """The default browse list: public, minus SOLD."""
    return public_listings().filter(sale_status__in=BROWSABLE_SALE_STATUSES)


def owned_listings(user):
    """The seller's own listings, whatever their state."""
    return Listing.objects.filter(seller=user)


def listings_visible_to(user):
    """Public rows, plus the caller's own, plus everything for operators.

    This is the queryset for a *detail* read. It is intentionally not the
    browse queryset: a seller must be able to open their own rejected draft,
    and an operator must be able to open a listing they hid.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return public_listings()
    if user.is_staff:
        return Listing.objects.all()
    return Listing.objects.filter(publicly_visible_q() | Q(seller=user))


def browse_queryset():
    """The browse list: public, not sold, joined for the list serializer.

    Operators are deliberately not an exception here. An operator who wants to
    see hidden or unapproved rows has the moderation views and the admin; if
    the public browse endpoint widened for staff, "what a visitor sees" and
    "what an operator sees on the same screen" would diverge, and that is the
    divergence the separate-queryset rule exists to prevent.
    """
    return (
        browsable_listings()
        .select_related("category", "seller")
        .prefetch_related("images")
    )


def orderable(listing: Listing) -> bool:
    """``orderable(l)`` - the precondition for accepting a new order."""
    # ``slots`` reads the app registry to find the orders model, which is only
    # populated once every app is loaded - so this import cannot be hoisted.
    from .slots import slot_held_by_other  # noqa: PLC0415

    return (
        listing.moderation_status == ModerationStatus.APPROVED
        and not listing.ops_hidden
        and listing.sale_status == SaleStatus.ON_SALE
        and listing.seller.state == "ACTIVE"
        and not slot_held_by_other(listing.pk)
    )


def upload_is_on_public_listing(upload_id) -> bool:
    """Is this upload an image of a listing anyone may read?

    Used by ``uploads.policies`` to decide whether a listing image may be
    served to a third party. Imported lazily there to keep the dependency
    one-directional: listings knows about uploads, uploads does not know about
    listings at import time.
    """
    from .models import ListingImage  # noqa: PLC0415

    return (
        ListingImage.objects.filter(upload_id=upload_id)
        .filter(
            publicly_visible_q(prefix="listing__"),
        )
        .exists()
    )
