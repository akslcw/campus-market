"""Builders for listing-shaped objects.

These create rows directly rather than driving the services, because most tests
need to *start* from a state (approved and on sale, pending review, hidden) that
the services deliberately make hard to reach. Tests of the transitions
themselves call the services - see ``test_services.py``.
"""

from __future__ import annotations

from itertools import count

from django.utils import timezone

from campus_market_api.listings.models import Category
from campus_market_api.listings.models import Favorite
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ListingCondition
from campus_market_api.listings.models import ListingImage
from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.tests.factories import make_upload

_category_names = count(1)


def make_category(name: str | None = None, **kwargs) -> Category:
    """A category, reusing the seeded one when the name is left alone."""
    if name is None:
        name = f"Category {next(_category_names)}"
    return Category.objects.get_or_create(name=name, defaults=kwargs)[0]


# A builder's signature is its interface, and every one of these is a named,
# defaulted field of the model: collapsing them into a dict would move the
# defaults to the call sites, which is the opposite of what a factory is for.
def make_listing(  # noqa: PLR0913
    seller,
    *,
    category: Category | None = None,
    title: str = "A used textbook",
    description: str = "Barely read.",
    price_cents: int = 2500,
    condition: str = ListingCondition.GOOD,
    moderation_status: str = ModerationStatus.DRAFT,
    sale_status: str = SaleStatus.OFF_SHELF,
    **kwargs,
) -> Listing:
    """A listing in a directly-specified state.

    The two axes are kept consistent with ``ck_listings_approved_to_list``: a
    listing that is not approved cannot be on sale, so an ON_SALE request
    implies approval unless the caller says otherwise.
    """
    if sale_status != SaleStatus.OFF_SHELF and moderation_status != (
        ModerationStatus.APPROVED
    ):
        moderation_status = ModerationStatus.APPROVED
    return Listing.objects.create(
        seller=seller,
        category=category or make_category(),
        title=title,
        description=description,
        price_cents=price_cents,
        condition=condition,
        moderation_status=moderation_status,
        sale_status=sale_status,
        **kwargs,
    )


def make_on_sale_listing(seller, **kwargs) -> Listing:
    """The common case: approved and buyable."""
    return make_listing(
        seller,
        moderation_status=ModerationStatus.APPROVED,
        sale_status=SaleStatus.ON_SALE,
        **kwargs,
    )


def make_pending_listing(seller, **kwargs) -> Listing:
    return make_listing(seller, moderation_status=ModerationStatus.PENDING, **kwargs)


def make_image(listing, upload, position: int = 0) -> ListingImage:
    """Attach an upload to a listing, restoring the state ``bind_images`` sets.

    Creating the row directly skips the service, which would leave the upload
    ``UNBOUND`` while something references it - a state the production path
    cannot produce, and one that would make a later assertion about binding
    pass or fail for the wrong reason.
    """
    image = ListingImage.objects.create(
        listing=listing,
        upload=upload,
        position=position,
    )
    Upload.objects.filter(pk=upload.pk).update(
        status=UploadStatus.BOUND,
        bound_at=timezone.now(),
    )
    upload.refresh_from_db()
    return image


def give_images(listing, count: int = 1) -> list[ListingImage]:
    """Attach ``count`` fresh uploads, owned by the listing's seller."""
    return [
        make_image(listing, make_upload(listing.seller), position=position)
        for position in range(count)
    ]


def make_favorite(user, listing) -> Favorite:
    return Favorite.objects.create(user=user, listing=listing)
