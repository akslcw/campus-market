"""Unfold admin dashboard callbacks.

The dashboard answers the one question an operator opens the back office with:
how much moderation work is waiting. Everything else (the queue itself, ticket
handling, order freezing) is a normal admin changelist or is out of this
batch's scope.
"""

# PLC0415 is off for this file, and only this file: the five imports in
# ``dashboard_callback`` have to happen inside the function. Unfold collects
# this callback during admin autodiscovery, which runs while the app registry is
# still being populated, so a module-scope import of ``listings.models`` here
# creates an import cycle at startup. Each import below sits under the comment
# that says so.
# ruff: noqa: PLC0415

from __future__ import annotations

from typing import TYPE_CHECKING

from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    # The two callbacks below are handed a request by Unfold; neither reads
    # anything off it, so the import is annotation-only.
    from django.http import HttpRequest


def environment_callback(request: HttpRequest) -> tuple[str, str]:
    """Label shown next to the site title, so a screenshot is never ambiguous.

    Returning a non-production label for a non-production deployment is a small
    thing that prevents a real class of mistake: acting on staging data while
    believing it is production.
    """
    if settings.DEBUG:
        return (_("Development"), "warning")
    return (_("Production"), "danger")


def dashboard_callback(request: HttpRequest, context: dict) -> dict:
    """Add moderation counters to the Unfold dashboard context."""
    # Imported here rather than at module scope so that admin autodiscovery
    # cannot create an import cycle during app loading.
    from campus_market_api.listings.models import Listing
    from campus_market_api.listings.models import ModerationStatus
    from campus_market_api.listings.visibility import browsable_listings
    from campus_market_api.users.models import User
    from campus_market_api.users.models import UserState

    listings = Listing.objects.all()

    context.update(
        {
            "campus_pending_moderation": listings.filter(
                moderation_status=ModerationStatus.PENDING,
            ).count(),
            # Deliberately the shared predicate rather than an inline
            # re-statement of "approved, not hidden, on sale, seller active".
            # A counter that quietly disagreed with the browse endpoint would
            # be worse than no counter: it is what an operator uses to decide
            # whether the marketplace looks healthy.
            "campus_on_sale": browsable_listings().count(),
            "campus_ops_hidden": listings.filter(ops_hidden=True).count(),
            "campus_banned_users": User.objects.filter(
                state=UserState.BANNED,
            ).count(),
            "campus_pending_moderation_url": reverse(
                "admin:listings_listing_changelist",
            )
            + "?moderation_status__exact=PENDING",
        },
    )
    return context
