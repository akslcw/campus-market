"""One rule, one definition.

The public predicate is asserted clause by clause, because each clause is a
separate way for a listing to leak: the wrong moderation state exposes an
unreviewed post, ``ops_hidden`` exposes something an operator took down, and a
banned seller's row exposes an account that was removed from the market. The
tests are written as "flip exactly one clause" so a failure names the clause
rather than the predicate.

``publicly_visible`` (a Python predicate over a loaded row) and
``publicly_visible_q`` (a queryset filter) must agree. They are asserted against
each other rather than duplicated, because the pair silently drifting is the
actual failure mode this module was written to prevent.
"""

from __future__ import annotations

import pytest

from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.listings.visibility import browsable_listings
from campus_market_api.listings.visibility import browse_queryset
from campus_market_api.listings.visibility import listings_visible_to
from campus_market_api.listings.visibility import orderable
from campus_market_api.listings.visibility import owned_listings
from campus_market_api.listings.visibility import public_listings
from campus_market_api.listings.visibility import publicly_visible
from campus_market_api.listings.visibility import publicly_visible_q
from campus_market_api.listings.visibility import upload_is_on_public_listing
from campus_market_api.users.tests.factories import BannedUserFactory
from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


class TestTheClauses:
    """Flip one clause at a time away from the visible baseline."""

    def test_the_baseline_is_visible(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        assert publicly_visible(listing) is True
        assert public_listings().filter(pk=listing.pk).exists()

    def test_an_unapproved_listing_is_not_visible(self, verified_user):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_a_pending_listing_is_not_visible(self, verified_user):
        """The state a seller most wants to check: their submission is not public."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.PENDING,
        )
        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_a_rejected_listing_is_not_visible(self, verified_user):
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.REJECTED,
        )
        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_an_off_shelf_listing_is_not_visible(self, verified_user):
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.OFF_SHELF,
        )
        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_an_operator_hidden_listing_is_not_visible(self, verified_user):
        """Approved and on sale, and still hidden - the flag is orthogonal."""
        listing = make_on_sale_listing(verified_user)
        listing.ops_hidden = True
        listing.ops_hidden_reason = "Counterfeit report under review"
        listing.ops_hidden_at = listing.created_at
        listing.save()

        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_a_banned_sellers_listing_is_not_visible(self):
        """Approved, on sale, but the account behind it is gone."""
        banned = BannedUserFactory(verified=True)
        listing = make_on_sale_listing(banned)

        assert publicly_visible(listing) is False
        assert not public_listings().filter(pk=listing.pk).exists()

    def test_a_sold_listing_is_still_readable(self, verified_user):
        """SOLD is off the browse list, not off the market's memory.

        A buyer following a link or a favourite from before the sale must still
        see what they were looking at, so the readable set is wider than the
        browsable one.
        """
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )

        assert publicly_visible(listing) is True
        assert public_listings().filter(pk=listing.pk).exists()
        assert not browsable_listings().filter(pk=listing.pk).exists()

    def test_a_reserved_listing_is_browsable(self, verified_user):
        """Reserved is still offered - just not orderable."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.RESERVED,
        )
        assert browsable_listings().filter(pk=listing.pk).exists()


class TestThePredicateAgreesWithTheQueryset:
    """The two halves of the module must not drift."""

    @pytest.mark.parametrize(
        ("moderation", "sale", "hidden"),
        [
            (ModerationStatus.APPROVED, SaleStatus.ON_SALE, False),
            (ModerationStatus.APPROVED, SaleStatus.SOLD, False),
            (ModerationStatus.APPROVED, SaleStatus.OFF_SHELF, False),
            (ModerationStatus.APPROVED, SaleStatus.ON_SALE, True),
            (ModerationStatus.DRAFT, SaleStatus.OFF_SHELF, False),
            (ModerationStatus.PENDING, SaleStatus.OFF_SHELF, False),
            (ModerationStatus.REJECTED, SaleStatus.OFF_SHELF, False),
        ],
    )
    def test_both_forms_agree(self, verified_user, moderation, sale, hidden):
        listing = make_listing(
            verified_user,
            moderation_status=moderation,
            sale_status=sale,
            ops_hidden=hidden,
            ops_hidden_reason="reason" if hidden else "",
            ops_hidden_at=listing_now() if hidden else None,
        )

        in_queryset = public_listings().filter(pk=listing.pk).exists()
        assert publicly_visible(listing) is in_queryset

    def test_the_relation_prefix_form_agrees_too(self, verified_user):
        """``prefix=`` is used by callers reaching a listing through a FK."""
        from campus_market_api.listings.models import ListingImage
        from campus_market_api.listings.tests.factories import give_images

        visible = make_on_sale_listing(verified_user)
        hidden = make_on_sale_listing(verified_user)
        hidden.ops_hidden = True
        hidden.ops_hidden_reason = "reason"
        hidden.ops_hidden_at = listing_now()
        hidden.save()
        give_images(visible)
        give_images(hidden)

        # Both listings have an image, so the count is the predicate's decision
        # and not an accident of the fixture having nothing to filter.
        assert ListingImage.objects.count() == 2
        assert (
            ListingImage.objects.filter(publicly_visible_q(prefix="listing__")).count()
            == 1
        )


class TestTheAudiences:
    def test_an_anonymous_reader_gets_public_rows_only(self, verified_user):
        public = make_on_sale_listing(verified_user)
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        visible = listings_visible_to(None)
        assert set(visible.values_list("pk", flat=True)) == {public.pk}
        assert draft.pk not in set(visible.values_list("pk", flat=True))

    def test_a_seller_sees_their_own_draft(self, verified_user):
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        assert listings_visible_to(verified_user).filter(pk=draft.pk).exists()

    def test_a_seller_does_not_see_someone_elses_draft(self, verified_user):
        other = UserFactory(verified=True)
        draft = make_listing(other, moderation_status=ModerationStatus.DRAFT)

        assert not listings_visible_to(verified_user).filter(pk=draft.pk).exists()
        assert listings_visible_to(other).filter(pk=draft.pk).exists()

    def test_an_operator_sees_everything(self, verified_user):
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        hidden = make_on_sale_listing(verified_user)
        hidden.ops_hidden = True
        hidden.ops_hidden_reason = "reason"
        hidden.ops_hidden_at = listing_now()
        hidden.save()

        operator = StaffUserFactory()
        visible = listings_visible_to(operator)
        assert visible.filter(pk=draft.pk).exists()
        assert visible.filter(pk=hidden.pk).exists()

    def test_a_seller_cannot_see_a_banned_users_draft(self):
        """The seller clause is "mine", not "any seller id I can guess"."""
        banned = BannedUserFactory(verified=True)
        draft = make_listing(banned, moderation_status=ModerationStatus.DRAFT)

        assert not listings_visible_to(UserFactory()).filter(pk=draft.pk).exists()


class TestTheBrowseQueryset:
    def test_it_excludes_sold_even_for_an_operator(self, verified_user):
        """The deliberate non-exception.

        If the browse list widened for staff, "what a visitor sees" and "what an
        operator sees on the same endpoint" would differ - and that divergence
        is exactly what the separate-queryset rule exists to prevent. Operators
        have the moderation views instead.
        """
        make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )
        assert browse_queryset().count() == 0

    def test_it_keeps_reserved_and_on_sale(self, verified_user):
        make_on_sale_listing(verified_user)
        make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.RESERVED,
        )
        assert browse_queryset().count() == 2

    def test_the_seller_clause_is_applied_there_too(self):
        banned = BannedUserFactory(verified=True)
        make_on_sale_listing(banned)
        assert browse_queryset().count() == 0


class TestOwnership:
    def test_owned_listings_returns_every_state(self, verified_user):
        make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        make_listing(verified_user, moderation_status=ModerationStatus.PENDING)
        make_on_sale_listing(verified_user)

        assert owned_listings(verified_user).count() == 3

    def test_owned_listings_does_not_leak_another_seller(self, verified_user):
        other = UserFactory(verified=True)
        make_on_sale_listing(other)

        assert owned_listings(verified_user).count() == 0


class TestOrderable:
    def test_an_on_sale_listing_is_orderable(self, verified_user):
        assert orderable(make_on_sale_listing(verified_user)) is True

    @pytest.mark.parametrize(
        "sale",
        [SaleStatus.OFF_SHELF, SaleStatus.RESERVED, SaleStatus.SOLD],
    )
    def test_only_on_sale_is_orderable(self, verified_user, sale):
        """``RESERVED`` is deliberately not orderable - a slot holder owns it."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=sale,
        )
        assert orderable(listing) is False

    def test_a_hidden_listing_is_not_orderable(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        listing.ops_hidden = True
        listing.ops_hidden_reason = "reason"
        listing.ops_hidden_at = listing_now()
        listing.save()

        assert orderable(listing) is False

    def test_a_banned_sellers_listing_is_not_orderable(self):
        banned = BannedUserFactory(verified=True)
        assert orderable(make_on_sale_listing(banned)) is False


class TestUploadVisibility:
    def test_an_image_of_a_public_listing_is_public(self, verified_user):
        from campus_market_api.listings.tests.factories import make_image
        from campus_market_api.uploads.tests.factories import make_upload

        upload = make_upload(verified_user)
        make_image(make_on_sale_listing(verified_user), upload)

        assert upload_is_on_public_listing(upload.pk) is True

    def test_an_image_of_a_hidden_listing_is_not_public(self, verified_user):
        from campus_market_api.listings.tests.factories import make_image
        from campus_market_api.uploads.tests.factories import make_upload

        upload = make_upload(verified_user)
        listing = make_on_sale_listing(verified_user)
        make_image(listing, upload)
        listing.ops_hidden = True
        listing.ops_hidden_reason = "reason"
        listing.ops_hidden_at = listing_now()
        listing.save()

        assert upload_is_on_public_listing(upload.pk) is False

    def test_an_unbound_upload_is_not_public(self, verified_user):
        from campus_market_api.uploads.tests.factories import make_upload

        assert upload_is_on_public_listing(make_upload(verified_user).pk) is False


def listing_now():
    from django.utils import timezone

    return timezone.now()
