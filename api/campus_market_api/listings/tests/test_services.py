"""Every write to a listing, and every way it is refused.

Two properties get more attention than the happy paths:

* **The review version guard (LIST-7).** An operator's decision is taken against
  the content version they opened. Every path that can change the content
  between "operator opened it" and "operator clicked" - an edit, a withdraw -
  is asserted to make the decision fail, because the alternative is approving
  something nobody read.
* **The sale axis is never written as a side effect.** Editing approved content
  demotes to PENDING and takes it off the shelf; rejecting does not touch the
  sale axis; hiding does not either. These are the subtle half of the two-axis
  model, and each is a rule someone could "simplify" away.
"""

from __future__ import annotations

import uuid

import pytest
from django.db import IntegrityError
from django.db import transaction

from campus_market_api.listings import services
from campus_market_api.listings.models import Category
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ListingImage
from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.listings.tests.factories import make_category
from campus_market_api.listings.tests.factories import make_image
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.listings.tests.factories import make_pending_listing
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.tests.factories import make_upload
from campus_market_api.users.tests.factories import StaffUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def content(**overrides) -> dict:
    data = {
        "title": "A used textbook",
        "description": "Barely read.",
        "price_cents": 2500,
        "condition": "GOOD",
        "category": make_category(),
    }
    data.update(overrides)
    return data


def operator() -> object:
    """A staff account. Moderation is not a superuser-only power."""
    return StaffUserFactory()


# --------------------------------------------------------------------------- #
# create
# --------------------------------------------------------------------------- #


class TestCreate:
    def test_it_starts_as_a_private_draft(self, verified_user):
        listing = services.create_listing(
            seller=verified_user,
            data=content(),
            upload_ids=[],
        )

        assert listing.moderation_status == ModerationStatus.DRAFT
        assert listing.sale_status == SaleStatus.OFF_SHELF
        assert listing.content_version == 1

    def test_it_binds_the_given_images_in_order(self, verified_user):
        uploads = [make_upload(verified_user) for _ in range(3)]

        listing = services.create_listing(
            seller=verified_user,
            data=content(),
            upload_ids=[u.pk for u in uploads],
        )

        images = list(listing.images.order_by("position"))
        assert [image.upload_id for image in images] == [u.pk for u in uploads]
        assert [image.position for image in images] == [0, 1, 2]
        assert all(
            Upload.objects.get(pk=u.pk).status == UploadStatus.BOUND for u in uploads
        )

    def test_it_refuses_an_upload_owned_by_someone_else(self, verified_user):
        """Otherwise a guessed id would publish another person's photo."""
        stranger = UserFactory(verified=True)
        upload = make_upload(stranger)

        with pytest.raises(services.ImageBindingRejected):
            services.create_listing(
                seller=verified_user,
                data=content(),
                upload_ids=[upload.pk],
            )

        assert not Listing.objects.exists()

    def test_it_refuses_an_inactive_category(self, verified_user):
        category = Category.objects.create(name="Closed", is_active=False)
        with pytest.raises(services.ListingIncomplete):
            services.create_listing(
                seller=verified_user,
                data=content(category=category),
                upload_ids=[],
            )

    def test_it_refuses_a_category_that_is_not_a_category(self, verified_user):
        with pytest.raises(services.ListingIncomplete):
            services.create_listing(
                seller=verified_user,
                data=content(category=999),
                upload_ids=[],
            )


# --------------------------------------------------------------------------- #
# edit
# --------------------------------------------------------------------------- #


class TestEdit:
    def test_a_stranger_cannot_edit(self, verified_user):
        listing = make_listing(verified_user)
        with pytest.raises(services.NotListingOwner):
            services.update_listing(
                listing_id=listing.pk,
                actor=UserFactory(verified=True),
                data=content(),
                upload_ids=None,
            )

    def test_a_pending_listing_cannot_be_edited(self, verified_user):
        """LIST-7: the operator is reading *this* version; the seller withdraws."""
        listing = make_pending_listing(verified_user)
        listing.title = "Changed while under review"
        with pytest.raises(services.InvalidListingTransition):
            services.update_listing(
                listing_id=listing.pk,
                actor=verified_user,
                data=content(title="Changed while under review"),
                upload_ids=None,
            )

    def test_a_sold_listing_cannot_be_edited(self, verified_user):
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )
        with pytest.raises(services.InvalidListingTransition):
            services.update_listing(
                listing_id=listing.pk,
                actor=verified_user,
                data=content(),
                upload_ids=None,
            )

    def test_a_draft_edit_keeps_it_a_draft(self, verified_user):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        updated = services.update_listing(
            listing_id=listing.pk,
            actor=verified_user,
            data=content(title="A newer textbook"),
            upload_ids=None,
        )

        assert updated.title == "A newer textbook"
        assert updated.moderation_status == ModerationStatus.DRAFT
        assert updated.content_version == 2

    def test_editing_approved_content_invalidates_the_approval(self, verified_user):
        """Contract: "approved edit removes public visibility and becomes PENDING"."""
        listing = make_on_sale_listing(verified_user, reviewed_by=operator())
        listing.reviewed_at = listing.created_at
        listing.save()
        assert listing.sale_status == SaleStatus.ON_SALE

        updated = services.update_listing(
            listing_id=listing.pk,
            actor=verified_user,
            data=content(price_cents=1900),
            upload_ids=None,
        )

        assert updated.moderation_status == ModerationStatus.PENDING
        assert updated.sale_status == SaleStatus.OFF_SHELF
        # The old decision is not evidence about the new content.
        assert updated.reviewed_by is None
        assert updated.reviewed_at is None
        assert updated.content_version == 2

    def test_omitting_images_leaves_them_alone(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        upload = make_upload(verified_user)
        make_image(listing, upload)

        services.update_listing(
            listing_id=listing.pk,
            actor=verified_user,
            data=content(),
            upload_ids=None,
        )

        assert ListingImage.objects.filter(listing=listing).count() == 1

    def test_sending_an_empty_list_removes_them_and_releases_the_uploads(
        self,
        verified_user,
    ):
        listing = make_on_sale_listing(verified_user)
        upload = make_upload(verified_user)
        make_image(listing, upload)

        services.update_listing(
            listing_id=listing.pk,
            actor=verified_user,
            data=content(),
            upload_ids=[],
        )

        assert ListingImage.objects.filter(listing=listing).count() == 0
        upload.refresh_from_db()
        assert upload.status == UploadStatus.ORPHAN


# --------------------------------------------------------------------------- #
# image binding
# --------------------------------------------------------------------------- #


class TestImageBinding:
    def test_positions_come_from_the_payload_order(self, verified_user):
        listing = make_listing(verified_user)
        first, second = make_upload(verified_user), make_upload(verified_user)

        services.bind_images(listing, verified_user, [second.pk, first.pk])

        images = list(listing.images.order_by("position"))
        assert [i.upload_id for i in images] == [second.pk, first.pk]

    def test_reordering_rewrites_positions(self, verified_user):
        listing = make_listing(verified_user)
        first, second = make_upload(verified_user), make_upload(verified_user)
        services.bind_images(listing, verified_user, [first.pk, second.pk])

        services.bind_images(listing, verified_user, [second.pk, first.pk])

        images = list(listing.images.order_by("position"))
        assert [i.upload_id for i in images] == [second.pk, first.pk]
        assert ListingImage.objects.filter(listing=listing).count() == 2

    def test_a_repeated_id_is_collapsed(self, verified_user):
        """A client bug must not produce two positions for one upload."""
        listing = make_listing(verified_user)
        upload = make_upload(verified_user)

        services.bind_images(listing, verified_user, [upload.pk, upload.pk])

        assert ListingImage.objects.filter(listing=listing).count() == 1

    def test_rebinding_the_same_listing_is_allowed(self, verified_user):
        """So a client can retry a save that did not get a response."""
        listing = make_listing(verified_user)
        upload = make_upload(verified_user)
        services.bind_images(listing, verified_user, [upload.pk])

        services.bind_images(listing, verified_user, [upload.pk])

        assert ListingImage.objects.filter(listing=listing).count() == 1

    def test_an_upload_bound_to_another_listing_is_refused(self, verified_user):
        other = make_listing(verified_user)
        upload = make_upload(verified_user)
        make_image(other, upload)

        listing = make_listing(verified_user)
        with pytest.raises(services.ImageBindingRejected):
            services.bind_images(listing, verified_user, [upload.pk])

    def test_an_upload_of_the_wrong_kind_is_refused(self, verified_user):
        """A chat attachment is not a listing photo, whatever it looks like."""
        listing = make_listing(verified_user)
        upload = make_upload(verified_user, kind=UploadKind.CHAT)

        with pytest.raises(services.ImageBindingRejected):
            services.bind_images(listing, verified_user, [upload.pk])

    def test_an_orphaned_upload_is_refused(self, verified_user):
        """The sweep has already decided this file's bytes are disposable.

        Reached through ``release_upload`` rather than a raw status write, so
        the row is in a state the production path can actually produce.
        """
        from campus_market_api.uploads.services import release_upload

        listing = make_listing(verified_user)
        upload = make_upload(verified_user)
        release_upload(upload)

        with pytest.raises(services.ImageBindingRejected):
            services.bind_images(listing, verified_user, [upload.pk])

    def test_an_unknown_upload_id_is_refused(self, verified_user):
        listing = make_listing(verified_user)
        with pytest.raises(services.ImageBindingRejected):
            services.bind_images(listing, verified_user, [uuid.uuid4()])

    def test_a_non_uuid_id_is_refused_not_a_crash(self, verified_user):
        listing = make_listing(verified_user)
        with pytest.raises(services.ImageBindingRejected):
            services.bind_images(listing, verified_user, ["not-a-uuid"])

    def test_more_than_nine_images_is_refused(self, verified_user):
        listing = make_listing(verified_user)
        uploads = [make_upload(verified_user) for _ in range(10)]

        with pytest.raises(services.TooManyImages):
            services.bind_images(listing, verified_user, [u.pk for u in uploads])


# --------------------------------------------------------------------------- #
# submit / withdraw
# --------------------------------------------------------------------------- #


class TestSubmit:
    def _ready(self, seller, **kwargs):
        listing = make_listing(seller, **kwargs)
        give_one_image(listing)
        return listing

    def test_a_draft_goes_to_pending(self, verified_user):
        listing = self._ready(verified_user)

        submitted = services.submit_listing(
            listing_id=listing.pk,
            actor=verified_user,
        )

        assert submitted.moderation_status == ModerationStatus.PENDING
        # Never touches the sale axis - it was and remains off the shelf.
        assert submitted.sale_status == SaleStatus.OFF_SHELF

    def test_a_rejected_listing_can_be_resubmitted(self, verified_user):
        listing = self._ready(
            verified_user,
            moderation_status=ModerationStatus.REJECTED,
        )

        submitted = services.submit_listing(
            listing_id=listing.pk,
            actor=verified_user,
        )

        assert submitted.moderation_status == ModerationStatus.PENDING
        assert submitted.reviewed_by is None

    def test_it_clears_the_previous_reviewer(self, verified_user):
        listing = self._ready(
            verified_user,
            moderation_status=ModerationStatus.REJECTED,
        )
        listing.reviewed_by = operator()
        listing.reviewed_at = listing.created_at
        listing.save()

        submitted = services.submit_listing(
            listing_id=listing.pk,
            actor=verified_user,
        )

        assert submitted.reviewed_by is None
        assert submitted.reviewed_at is None

    def test_a_stranger_cannot_submit(self, verified_user):
        listing = self._ready(verified_user)
        with pytest.raises(services.NotListingOwner):
            services.submit_listing(
                listing_id=listing.pk,
                actor=UserFactory(verified=True),
            )

    def test_it_refuses_a_listing_with_no_image(self, verified_user):
        listing = make_listing(verified_user)
        with pytest.raises(services.ListingIncomplete):
            services.submit_listing(listing_id=listing.pk, actor=verified_user)

    def test_it_refuses_a_blank_title(self, verified_user):
        listing = self._ready(verified_user)
        Listing.objects.filter(pk=listing.pk).update(title="   ")

        with pytest.raises(services.ListingIncomplete):
            services.submit_listing(listing_id=listing.pk, actor=verified_user)

    def test_it_refuses_an_already_approved_listing(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        with pytest.raises(services.InvalidListingTransition):
            services.submit_listing(listing_id=listing.pk, actor=verified_user)

    def test_it_refuses_an_already_pending_listing(self, verified_user):
        listing = make_pending_listing(verified_user)
        with pytest.raises(services.InvalidListingTransition):
            services.submit_listing(listing_id=listing.pk, actor=verified_user)


class TestWithdraw:
    def test_a_pending_listing_returns_to_draft(self, verified_user):
        listing = make_pending_listing(verified_user)

        withdrawn = services.withdraw_submission(
            listing_id=listing.pk,
            actor=verified_user,
        )

        assert withdrawn.moderation_status == ModerationStatus.DRAFT

    def test_a_stranger_cannot_withdraw(self, verified_user):
        listing = make_pending_listing(verified_user)
        with pytest.raises(services.NotListingOwner):
            services.withdraw_submission(
                listing_id=listing.pk,
                actor=UserFactory(verified=True),
            )

    def test_an_approved_listing_cannot_be_withdrawn(self, verified_user):
        """Taking an approved listing down is ``off-shelf``, not withdrawal."""
        listing = make_on_sale_listing(verified_user)
        with pytest.raises(services.InvalidListingTransition):
            services.withdraw_submission(listing_id=listing.pk, actor=verified_user)


# --------------------------------------------------------------------------- #
# off shelf / delete
# --------------------------------------------------------------------------- #


class TestTakeOffShelf:
    def test_an_on_sale_listing_goes_off_shelf(self, verified_user):
        listing = make_on_sale_listing(verified_user)

        taken = services.take_off_shelf(listing_id=listing.pk, actor=verified_user)

        assert taken.sale_status == SaleStatus.OFF_SHELF
        # Still approved: the seller hid it, they did not un-approve it.
        assert taken.moderation_status == ModerationStatus.APPROVED

    @pytest.mark.parametrize(
        "sale",
        [SaleStatus.OFF_SHELF, SaleStatus.RESERVED, SaleStatus.SOLD],
    )
    def test_only_an_on_sale_listing_can_be_taken_off(self, verified_user, sale):
        """``RESERVED`` is refused rather than silently honoured (R3)."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=sale,
        )
        with pytest.raises(services.InvalidListingTransition):
            services.take_off_shelf(listing_id=listing.pk, actor=verified_user)

    def test_a_stranger_cannot_take_it_off(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        with pytest.raises(services.NotListingOwner):
            services.take_off_shelf(
                listing_id=listing.pk,
                actor=UserFactory(verified=True),
            )


class TestDeleteDraft:
    def test_a_draft_is_removed_and_its_uploads_released(self, verified_user):
        listing = make_listing(verified_user)
        upload = make_upload(verified_user)
        make_image(listing, upload)

        services.delete_draft(listing_id=listing.pk, actor=verified_user)

        assert not Listing.objects.filter(pk=listing.pk).exists()
        upload.refresh_from_db()
        assert upload.status == UploadStatus.ORPHAN

    def test_a_pending_listing_cannot_be_deleted(self, verified_user):
        listing = make_pending_listing(verified_user)
        with pytest.raises(services.InvalidListingTransition):
            services.delete_draft(listing_id=listing.pk, actor=verified_user)
        assert Listing.objects.filter(pk=listing.pk).exists()

    def test_an_approved_listing_cannot_be_deleted(self, verified_user):
        """Only the seller's unsubmitted work is theirs to destroy."""
        listing = make_on_sale_listing(verified_user)
        with pytest.raises(services.InvalidListingTransition):
            services.delete_draft(listing_id=listing.pk, actor=verified_user)

    def test_a_stranger_cannot_delete(self, verified_user):
        listing = make_listing(verified_user)
        with pytest.raises(services.NotListingOwner):
            services.delete_draft(
                listing_id=listing.pk,
                actor=UserFactory(verified=True),
            )


# --------------------------------------------------------------------------- #
# the operator approving and rejecting
# --------------------------------------------------------------------------- #


class TestApprove:
    def test_it_approves_and_lists_the_listing(self, verified_user):
        """R1: an approved listing with no obstacle goes on sale in the same step."""
        ops = operator()
        listing = make_pending_listing(verified_user)

        approved = services.approve_listing(
            listing_id=listing.pk,
            ops=ops,
            reviewed_version=listing.content_version,
        )

        assert approved.moderation_status == ModerationStatus.APPROVED
        assert approved.sale_status == SaleStatus.ON_SALE
        assert approved.reviewed_by == ops
        assert approved.reviewed_at is not None

    def test_it_clears_a_previous_rejection_reason(self, verified_user):
        ops = operator()
        listing = make_pending_listing(verified_user)
        Listing.objects.filter(pk=listing.pk).update(rejection_reason="Too vague")

        approved = services.approve_listing(
            listing_id=listing.pk,
            ops=ops,
            reviewed_version=listing.content_version,
        )

        assert approved.rejection_reason == ""

    def test_a_hidden_listing_is_approved_but_not_listed(self, verified_user):
        """R1 does not resurrect something an operator took down."""
        ops = operator()
        listing = make_pending_listing(verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        approved = services.approve_listing(
            listing_id=listing.pk,
            ops=ops,
            reviewed_version=listing.content_version,
        )

        assert approved.moderation_status == ModerationStatus.APPROVED
        assert approved.sale_status == SaleStatus.OFF_SHELF

    def test_a_pending_listing_cannot_be_reserved_while_unapproved(self, verified_user):
        """Why ``_apply_r1``'s non-``OFF_SHELF`` branch is unreachable today.

        An unapproved row is not allowed to be on the sale axis at all, so a
        PENDING listing is necessarily ``OFF_SHELF`` and R1 always lists it. The
        branch stays as the guard for when orders can set ``RESERVED``; this
        test pins the constraint that makes it dead code until then, so nobody
        removes it believing it is untested.
        """
        listing = make_pending_listing(verified_user)

        with pytest.raises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=listing.pk).update(
                sale_status=SaleStatus.RESERVED,
            )

    def test_it_refuses_a_listing_that_is_not_pending(self, verified_user):
        ops = operator()
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        with pytest.raises(services.ReviewConflict):
            services.approve_listing(
                listing_id=listing.pk,
                ops=ops,
                reviewed_version=listing.content_version,
            )

    def test_a_stale_version_is_refused(self, verified_user):
        """The operator opened version 1; the seller edited to version 2."""
        ops = operator()
        listing = make_pending_listing(verified_user)
        give_one_image(listing)
        opened_version = listing.content_version
        # The seller edits... except PENDING refuses edits, so this is the
        # withdraw-then-resubmit path, which is what actually bumps the version
        # while the operator has the page open.
        services.withdraw_submission(listing_id=listing.pk, actor=verified_user)
        services.submit_listing(listing_id=listing.pk, actor=verified_user)
        Listing.objects.filter(pk=listing.pk).update(
            content_version=opened_version + 1,
        )

        with pytest.raises(services.ReviewConflict):
            services.approve_listing(
                listing_id=listing.pk,
                ops=ops,
                reviewed_version=opened_version,
            )

        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.PENDING
        assert listing.reviewed_by is None

    def test_a_withdrawn_listing_cannot_be_approved(self, verified_user):
        """The race the guard exists for: operator has it open, seller takes it back."""
        ops = operator()
        listing = make_pending_listing(verified_user)
        version = listing.content_version

        services.withdraw_submission(listing_id=listing.pk, actor=verified_user)

        with pytest.raises(services.ReviewConflict):
            services.approve_listing(
                listing_id=listing.pk,
                ops=ops,
                reviewed_version=version,
            )

        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.DRAFT


class TestReject:
    def test_it_rejects_with_a_reason(self, verified_user):
        ops = operator()
        listing = make_pending_listing(verified_user)

        rejected = services.reject_listing(
            listing_id=listing.pk,
            ops=ops,
            reason="The photos do not show the damage described.",
            reviewed_version=listing.content_version,
        )

        assert rejected.moderation_status == ModerationStatus.REJECTED
        assert "damage" in rejected.rejection_reason
        assert rejected.reviewed_by == ops

    def test_it_leaves_the_sale_axis_alone(self, verified_user):
        ops = operator()
        listing = make_pending_listing(verified_user)
        Listing.objects.filter(pk=listing.pk).update(sale_status=SaleStatus.OFF_SHELF)

        rejected = services.reject_listing(
            listing_id=listing.pk,
            ops=ops,
            reason="Not a real listing.",
            reviewed_version=listing.content_version,
        )

        assert rejected.sale_status == SaleStatus.OFF_SHELF

    def test_an_empty_reason_is_refused(self, verified_user):
        """A rejection with no reason is unactionable for the seller."""
        ops = operator()
        listing = make_pending_listing(verified_user)

        with pytest.raises(services.ListingIncomplete):
            services.reject_listing(
                listing_id=listing.pk,
                ops=ops,
                reason="   ",
                reviewed_version=listing.content_version,
            )

    def test_a_stale_version_is_refused(self, verified_user):
        ops = operator()
        listing = make_pending_listing(verified_user)
        Listing.objects.filter(pk=listing.pk).update(content_version=99)

        with pytest.raises(services.ReviewConflict):
            services.reject_listing(
                listing_id=listing.pk,
                ops=ops,
                reason="Not right.",
                reviewed_version=1,
            )


# --------------------------------------------------------------------------- #
# the operator hiding and unhiding
# --------------------------------------------------------------------------- #


class TestHideAndUnhide:
    def test_hiding_does_not_erase_a_completed_sale(self, verified_user):
        """LIST-5. Writing the hide on the sale axis would lose the SOLD record."""
        ops = operator()
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )

        hidden = services.hide_listing(
            listing_id=listing.pk,
            ops=ops,
            reason="Counterfeit report under review",
        )

        assert hidden.ops_hidden is True
        assert hidden.sale_status == SaleStatus.SOLD
        assert hidden.ops_hidden_by == ops
        assert hidden.ops_hidden_at is not None

    def test_a_hidden_listing_is_no_longer_public(self, verified_user):
        from campus_market_api.listings.visibility import publicly_visible

        ops = operator()
        listing = make_on_sale_listing(verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        listing.refresh_from_db()
        assert publicly_visible(listing) is False

    def test_an_empty_reason_is_refused(self, verified_user):
        ops = operator()
        listing = make_on_sale_listing(verified_user)

        with pytest.raises(services.ListingIncomplete):
            services.hide_listing(listing_id=listing.pk, ops=ops, reason="")

    def test_hiding_twice_is_refused(self, verified_user):
        ops = operator()
        listing = make_on_sale_listing(verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        with pytest.raises(services.InvalidListingTransition):
            services.hide_listing(listing_id=listing.pk, ops=ops, reason="Again")

    def test_unhiding_clears_the_audit_fields(self, verified_user):
        ops = operator()
        listing = make_on_sale_listing(verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        shown = services.unhide_listing(listing_id=listing.pk, ops=ops)

        assert shown.ops_hidden is False
        assert shown.ops_hidden_reason == ""
        assert shown.ops_hidden_at is None
        assert shown.ops_hidden_by is None

    def test_unhiding_does_not_re_list_a_seller_off_shelf_listing(self, verified_user):
        """The deliberate decision, asserted so it cannot drift silently.

        "Visibility recovers per R2" is read as the *predicate* recovering. If
        unhiding rewrote the sale axis, an operator hide/unhide pair would
        silently put a listing the seller had taken down back on the market.
        """
        ops = operator()
        listing = make_on_sale_listing(verified_user)
        services.take_off_shelf(listing_id=listing.pk, actor=verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        shown = services.unhide_listing(listing_id=listing.pk, ops=ops)

        assert shown.sale_status == SaleStatus.OFF_SHELF

    def test_unhiding_a_visible_listing_is_refused(self, verified_user):
        ops = operator()
        listing = make_on_sale_listing(verified_user)

        with pytest.raises(services.InvalidListingTransition):
            services.unhide_listing(listing_id=listing.pk, ops=ops)


# --------------------------------------------------------------------------- #
# favourites
# --------------------------------------------------------------------------- #


class TestFavorites:
    def test_adding_is_idempotent(self, verified_user):
        listing = make_on_sale_listing(verified_user)

        assert services.add_favorite(user=verified_user, listing_id=listing.pk) is True
        assert services.add_favorite(user=verified_user, listing_id=listing.pk) is False

    def test_a_non_public_listing_cannot_be_favorited(self, verified_user):
        """``None`` rather than ``False``: the listing was not available at all.

        Favouriting a draft would let a client confirm which ids exist, and
        would leave a favourite that can never be displayed.
        """
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        assert services.add_favorite(user=verified_user, listing_id=draft.pk) is None

    def test_a_hidden_listing_cannot_be_favorited(self, verified_user):
        ops = operator()
        listing = make_on_sale_listing(verified_user)
        services.hide_listing(listing_id=listing.pk, ops=ops, reason="Reported")

        assert services.add_favorite(user=verified_user, listing_id=listing.pk) is None

    def test_a_sold_listing_can_still_be_favorited(self, verified_user):
        """SOLD is off the browse list, but it is still readable."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )
        assert services.add_favorite(user=verified_user, listing_id=listing.pk) is True

    def test_removing_is_idempotent(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        services.add_favorite(user=verified_user, listing_id=listing.pk)

        assert (
            services.remove_favorite(user=verified_user, listing_id=listing.pk) is True
        )
        assert (
            services.remove_favorite(user=verified_user, listing_id=listing.pk) is False
        )

    def test_a_favorite_is_private_to_its_owner(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        other = UserFactory(verified=True)
        services.add_favorite(user=verified_user, listing_id=listing.pk)

        assert services.remove_favorite(user=other, listing_id=listing.pk) is False
        assert services.add_favorite(user=other, listing_id=listing.pk) is True


# --------------------------------------------------------------------------- #
# the database's own guarantees
# --------------------------------------------------------------------------- #


class TestTheDatabaseConstraints:
    def test_an_unapproved_listing_cannot_be_on_sale(self, verified_user):
        """``ck_listings_approved_to_list``, not a code path's diligence."""
        listing = make_on_sale_listing(verified_user)

        with pytest.raises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=listing.pk).update(
                moderation_status=ModerationStatus.DRAFT,
            )

    def test_a_hidden_listing_must_say_why_and_when(self, verified_user):
        """``ck_listings_ops_hidden`` - stricter than the design's NOT NULL rule.

        An empty string is non-NULL in SQL, so the literal design rule would
        accept a hidden listing with no reason. The constraint requires text.
        """
        listing = make_on_sale_listing(verified_user)

        with pytest.raises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=listing.pk).update(
                ops_hidden=True,
                ops_hidden_at=None,
            )

    def test_an_unhidden_listing_cannot_claim_a_reason(self, verified_user):
        listing = make_on_sale_listing(verified_user)

        with pytest.raises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=listing.pk).update(
                ops_hidden=False,
                ops_hidden_reason="leftover text",
            )

    def test_a_negative_price_is_refused(self, verified_user):
        """INV-4 lives in the database as well as the serializer."""
        listing = make_listing(verified_user)

        with pytest.raises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=listing.pk).update(price_cents=-1)

    def test_one_upload_cannot_be_two_listing_images(self, verified_user):
        listing = make_listing(verified_user)
        upload = make_upload(verified_user)
        make_image(listing, upload)

        with pytest.raises(IntegrityError), transaction.atomic():
            ListingImage.objects.create(listing=listing, upload=upload, position=1)

    def test_check_constraints_are_named_for_what_they_guard(self):
        """A rename is a migration; asserting the names keeps the guard findable."""
        # ``_meta.constraints`` is how Django exposes declared constraints; the
        # migration state has no other reader.
        names = {c.name for c in Listing._meta.constraints}  # noqa: SLF001
        assert {
            "ck_listings_price_non_negative",
            "ck_listings_approved_to_list",
            "ck_listings_ops_hidden",
        } <= names


def give_one_image(listing) -> None:
    make_image(listing, make_upload(listing.seller))
