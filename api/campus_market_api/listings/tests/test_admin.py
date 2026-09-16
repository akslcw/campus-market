"""The moderation console.

The admin is the *only* place a review decision is taken, so what is asserted
here is mostly about what the console must not let an operator do:

* no editable status column, because a dropdown would approve content the
  operator never read and leave no record of the decision;
* no "add" and no "delete", because listings and their images belong to their
  seller;
* an operator without a TOTP device never reaches any of it.

The actions themselves are asserted to go through the domain services, which is
what gives them the version guard and the ``reviewed_by``/``reviewed_at`` audit
trail.
"""

from __future__ import annotations

import pytest
from django.urls import reverse

from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.listings.tests.factories import make_pending_listing
from campus_market_api.users.tests.factories import StaffUserFactory

pytestmark = pytest.mark.django_db


def change_url(listing) -> str:
    return reverse("admin:listings_listing_change", args=[listing.pk])


def changelist_url() -> str:
    return reverse("admin:listings_listing_changelist")


def dialog_post(client, url: str, **fields):
    """POST a dialog action the way the rendered form does.

    Unfold's ``BaseDialogForm`` carries a required hidden ``_form_submitted``
    field, so a POST without it is treated as an unsubmitted form and the dialog
    is redisplayed - which is correct behaviour and a silent trap for a test
    that only sends the visible inputs.
    """
    return client.post(url, data={"_form_submitted": "1", **fields})


class TestReachingTheConsole:
    def test_an_operator_with_a_device_can_open_the_changelist(self, staff_client):
        assert staff_client.get(changelist_url()).status_code == 200

    def test_a_non_staff_user_cannot(self, client):
        from campus_market_api.users.tests.factories import UserFactory

        client.force_login(UserFactory(verified=True))
        response = client.get(changelist_url())
        # Django sends a non-staff user to the login page rather than the admin.
        assert response.status_code in (302, 403)

    def test_an_operator_without_a_device_is_sent_to_enrollment(self, client):
        operator = StaffUserFactory()
        client.force_login(operator)

        response = client.get(changelist_url())

        assert response.status_code == 302
        assert "/accounts/2fa/totp/activate/" in response["Location"]


class TestTheConsoleIsReadOnlyForStatus:
    def test_there_is_no_add_form(self, staff_client):
        """A listing created here would have no seller who agreed to publish it."""
        assert (
            staff_client.get(reverse("admin:listings_listing_add")).status_code == 403
        )

    def test_there_is_no_delete(self, staff_client, verified_user):
        listing = make_listing(verified_user)
        assert (
            staff_client.get(
                reverse(
                    "admin:listings_listing_delete",
                    args=[listing.pk],
                ),
            ).status_code
            == 403
        )

    def test_the_status_columns_are_declared_read_only(self):
        """The class-level declaration, which is what actually prevents the edit.

        The rendered form is checked below too, but asserting the declaration
        catches a change to ``fieldsets``/``readonly_fields`` that the template
        happens to paper over.
        """
        from campus_market_api.listings.admin import ListingAdmin

        assert {
            "moderation_status",
            "sale_status",
            "ops_hidden",
            "content_version",
            "reviewed_by",
            "reviewed_at",
        } <= set(ListingAdmin.readonly_fields)

    def test_the_status_columns_render_without_editable_widgets(
        self,
        staff_client,
        verified_user,
    ):
        """An editable dropdown is the back-office bypass the design forbids."""
        listing = make_pending_listing(verified_user)

        html = staff_client.get(change_url(listing)).content.decode()

        # Nothing is named for these fields, so there is nothing to submit.
        for field in ("moderation_status", "sale_status", "ops_hidden"):
            assert f'name="{field}"' not in html
        assert "<select" not in html
        # But the state is still visible to the operator reading the page.
        assert "PENDING" in html

    def test_the_images_inline_cannot_add_or_delete(self, superuser, verified_user):
        """Binding goes through the API, which checks ownership and state."""
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        from campus_market_api.listings.admin import ListingImageInline
        from campus_market_api.listings.models import Listing

        request = RequestFactory().get("/")
        request.user = superuser
        inline = ListingImageInline(Listing, site)

        assert inline.has_add_permission(request) is False
        assert inline.has_delete_permission(request) is False


class TestApproveAction:
    def url(self, listing) -> str:
        return reverse("admin:listings_listing_approve_one", args=[listing.pk])

    def test_it_approves_and_lists(self, staff_client, superuser, verified_user):
        listing = make_pending_listing(verified_user)

        response = staff_client.post(self.url(listing))

        assert response.status_code == 302
        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.APPROVED
        assert listing.sale_status == SaleStatus.ON_SALE
        assert listing.reviewed_by == superuser
        assert listing.reviewed_at is not None

    def test_it_reports_a_refusal_instead_of_crashing(
        self,
        staff_client,
        verified_user,
    ):
        """Approving something that is not pending is an operator mistake, not a 500."""
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        before = listing.moderation_status

        response = staff_client.post(self.url(listing))

        assert response.status_code == 302
        listing.refresh_from_db()
        assert listing.moderation_status == before

    def test_a_stale_page_cannot_approve_changed_content(
        self,
        staff_client,
        verified_user,
    ):
        """The version guard applies to the button, not just to the API."""
        listing = make_pending_listing(verified_user)
        # The seller withdraws while the operator has the page open; the row now
        # holds a different version than the one the operator was shown.
        Listing.objects.filter(pk=listing.pk).update(
            moderation_status=ModerationStatus.DRAFT,
            content_version=listing.content_version + 1,
        )

        staff_client.post(self.url(listing))

        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.DRAFT
        assert listing.reviewed_by is None


class TestRejectAction:
    def url(self, listing) -> str:
        return reverse("admin:listings_listing_reject_one", args=[listing.pk])

    def test_it_rejects_with_the_typed_reason(self, staff_client, verified_user):
        listing = make_pending_listing(verified_user)

        response = dialog_post(
            staff_client,
            self.url(listing),
            reason="The photos do not show the damage.",
        )

        assert response.status_code == 302
        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.REJECTED
        assert "damage" in listing.rejection_reason

    def test_an_empty_reason_is_refused(self, staff_client, verified_user):
        listing = make_pending_listing(verified_user)

        response = dialog_post(staff_client, self.url(listing), reason="   ")

        assert response.status_code == 200  # the dialog is redisplayed
        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.PENDING


class TestHideAndUnhideActions:
    def hide_url(self, listing) -> str:
        return reverse("admin:listings_listing_hide_one", args=[listing.pk])

    def unhide_url(self, listing) -> str:
        return reverse("admin:listings_listing_unhide_one", args=[listing.pk])

    def test_hiding_keeps_the_sale_record(self, staff_client, superuser, verified_user):
        listing = make_on_sale_listing(verified_user)

        dialog_post(staff_client, self.hide_url(listing), reason="Reported")

        listing.refresh_from_db()
        assert listing.ops_hidden is True
        assert listing.ops_hidden_by == superuser
        # LIST-5: the sale axis is untouched, so ON_SALE is still on record.
        assert listing.sale_status == SaleStatus.ON_SALE

    def test_a_hidden_listing_can_be_shown_again(self, staff_client, verified_user):
        listing = make_on_sale_listing(verified_user)
        dialog_post(staff_client, self.hide_url(listing), reason="Reported")

        dialog_post(staff_client, self.unhide_url(listing))

        listing.refresh_from_db()
        assert listing.ops_hidden is False
        assert listing.ops_hidden_reason == ""

    def test_unhiding_does_not_re_list_a_seller_off_shelf_listing(
        self,
        staff_client,
        verified_user,
    ):
        """The hide/unhide pair must not silently re-publish a taken-down listing."""
        from campus_market_api.listings import services

        listing = make_on_sale_listing(verified_user)
        services.take_off_shelf(listing_id=listing.pk, actor=verified_user)
        dialog_post(staff_client, self.hide_url(listing), reason="Reported")

        staff_client.post(self.unhide_url(listing))

        listing.refresh_from_db()
        assert listing.sale_status == SaleStatus.OFF_SHELF


class TestTheModerationPermission:
    def test_a_non_staff_user_cannot_post_an_action(self, client, verified_user):
        from campus_market_api.users.tests.factories import UserFactory

        listing = make_pending_listing(verified_user)
        client.force_login(UserFactory(verified=True))

        response = client.post(
            reverse("admin:listings_listing_approve_one", args=[listing.pk]),
        )

        assert response.status_code in (302, 403)
        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.PENDING

    def test_an_anonymous_post_does_not_approve(self, client, verified_user):
        listing = make_pending_listing(verified_user)

        client.post(reverse("admin:listings_listing_approve_one", args=[listing.pk]))

        listing.refresh_from_db()
        assert listing.moderation_status == ModerationStatus.PENDING


class TestBulkApprove:
    def test_the_changelist_action_is_registered(self, staff_client):
        response = staff_client.get(changelist_url())
        assert response.status_code == 200
        assert "approve_selected" in response.content.decode()
