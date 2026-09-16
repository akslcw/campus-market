"""The listing HTTP surface.

Three properties are asserted here rather than incidental behaviour:

* **``?seller=`` narrows, never widens.** A filter is the easiest place to
  accidentally re-implement visibility, so it is checked against a banned
  seller and another seller's draft.
* **Visibility is decided by the queryset the caller is allowed, not by a
  permission check bolted on afterwards.** A stranger gets a 404 for a draft,
  not a 403 - the same answer as for an id that does not exist.
* **No seller email ever leaves the API.** The seller is serialised through
  ``display_name`` alone.
"""

from __future__ import annotations

import uuid

import pytest
from drf_spectacular.generators import SchemaGenerator

from campus_market_api.listings.models import Favorite
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ModerationStatus
from campus_market_api.listings.models import SaleStatus
from campus_market_api.listings.tests.factories import give_images
from campus_market_api.listings.tests.factories import make_category
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.listings.tests.factories import make_on_sale_listing
from campus_market_api.listings.tests.factories import make_pending_listing
from campus_market_api.uploads.tests.factories import make_upload
from campus_market_api.users.models import User
from campus_market_api.users.models import UserState
from campus_market_api.users.tests.factories import BannedUserFactory
from campus_market_api.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

LIST_URL = "/api/v1/listings/"


def detail_url(listing_id) -> str:
    return f"/api/v1/listings/{listing_id}/"


def build_schema() -> dict:
    """The generated OpenAPI document, as the plain dict it serialises to.

    Built through the same generator ``manage.py spectacular`` uses, so a test
    cannot pass against a document the shipped one does not match. ``public``
    drops the endpoints the caller may not see rather than the ones that need a
    session, which is what makes the anonymous result the full business API.
    """
    return SchemaGenerator().get_schema(request=None, public=True)


def post_listing(client, **overrides):
    payload = {
        "title": "A used textbook",
        "description": "Barely read.",
        "price_cents": 2500,
        "category": make_category().pk,
        "condition": "GOOD",
    }
    payload.update(overrides)
    return client.post(LIST_URL, data=payload, content_type="application/json")


class TestBrowse:
    def test_it_lists_public_listings_without_a_session(self, client, verified_user):
        make_on_sale_listing(verified_user, title="Findable")

        response = client.get(LIST_URL)

        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        assert body["results"][0]["title"] == "Findable"

    def test_the_envelope_is_the_contract_shape(self, client, verified_user):
        make_on_sale_listing(verified_user)

        body = client.get(LIST_URL).json()

        assert set(body) == {"count", "next", "previous", "results"}

    def test_it_hides_drafts_pending_and_rejected(self, client, verified_user):
        for status in (
            ModerationStatus.DRAFT,
            ModerationStatus.PENDING,
            ModerationStatus.REJECTED,
        ):
            make_listing(verified_user, moderation_status=status)

        assert client.get(LIST_URL).json()["count"] == 0

    def test_it_hides_sold_listings(self, client, verified_user):
        make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )
        assert client.get(LIST_URL).json()["count"] == 0

    def test_it_hides_an_operator_hidden_listing(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        listing.ops_hidden = True
        listing.ops_hidden_reason = "Reported"
        listing.ops_hidden_at = listing.created_at
        listing.save()

        assert client.get(LIST_URL).json()["count"] == 0

    def test_it_hides_a_banned_sellers_listing(self, client):
        make_on_sale_listing(BannedUserFactory(verified=True))
        assert client.get(LIST_URL).json()["count"] == 0

    def test_search_matches_title_and_description(self, client, verified_user):
        make_on_sale_listing(verified_user, title="Calculus, 8th edition")
        make_on_sale_listing(verified_user, title="A lamp", description="IKEA lamp")

        assert client.get(LIST_URL, {"q": "calculus"}).json()["count"] == 1
        assert client.get(LIST_URL, {"q": "IKEA"}).json()["count"] == 1
        assert client.get(LIST_URL, {"q": "nothing"}).json()["count"] == 0

    def test_the_category_filter_narrows(self, client, verified_user):
        first = make_category("Books")
        second = make_category("Electronics")
        make_on_sale_listing(verified_user, category=first)
        make_on_sale_listing(verified_user, category=second)

        body = client.get(LIST_URL, {"category": first.pk}).json()
        assert body["count"] == 1

    def test_sorting_by_price_works_both_ways(self, client, verified_user):
        make_on_sale_listing(verified_user, title="Cheap", price_cents=100)
        make_on_sale_listing(verified_user, title="Pricey", price_cents=9000)

        ascending = client.get(LIST_URL, {"sort": "price_asc"}).json()["results"]
        descending = client.get(LIST_URL, {"sort": "price_desc"}).json()["results"]

        assert [row["title"] for row in ascending] == ["Cheap", "Pricey"]
        assert [row["title"] for row in descending] == ["Pricey", "Cheap"]

    def test_an_unknown_sort_is_a_400_not_a_500(self, client):
        """``sort`` is a closed set, never spliced into ``order_by``."""
        assert client.get(LIST_URL, {"sort": "secret_column"}).status_code == 400

    def test_the_ordering_parameter_is_not_a_second_sort(self, client, verified_user):
        """``?ordering=`` is inert here, and the schema no longer advertises it.

        ``DEFAULT_FILTER_BACKENDS`` puts DRF's ``OrderingFilter`` on every view,
        so drf-spectacular documented ``ordering`` on this endpoint - but this
        viewset overrides ``filter_queryset`` and never calls the parent, which
        means the parameter has no effect at all. A client that sent
        ``?ordering=price_cents`` believing it would get a price-ordered page
        would get ``newest`` instead, silently: ``sort`` is the only ordering
        control, and it is a closed set.

        Both halves are pinned. The runtime half is the assertion below; the
        documented half is in ``test_the_schema_declares_the_real_query_parameters``,
        because a parameter that is advertised but ignored is a defect in the
        contract a generated client is built from.
        """
        make_on_sale_listing(verified_user, title="Cheap", price_cents=100)
        make_on_sale_listing(verified_user, title="Pricey", price_cents=9000)

        body = client.get(LIST_URL, {"ordering": "price_cents"}).json()

        assert [row["title"] for row in body["results"]] == ["Pricey", "Cheap"]

    def test_the_schema_declares_the_real_query_parameters(self):
        """The published parameters are the ones ``filter_queryset`` reads.

        Read from the generated schema rather than from a hand-written list:
        the front end builds its client from this document, so "the schema says
        ``ordering`` but the server ignores it" is a contract bug, not a
        documentation nicety.
        """
        operation = build_schema()["paths"]["/api/v1/listings/"]["get"]

        assert {parameter["name"] for parameter in operation["parameters"]} == {
            "q",
            "category",
            "seller",
            "sort",
            "page",
            "page_size",
        }

    def test_pagination_is_bounded(self, client, verified_user):
        for _ in range(3):
            make_on_sale_listing(verified_user)

        body = client.get(LIST_URL, {"page_size": 2}).json()
        assert body["count"] == 3
        assert len(body["results"]) == 2
        assert body["next"]

    def test_the_page_size_ceiling_cannot_be_lifted(self, client, verified_user):
        """``?page_size=100000`` must not turn the endpoint into a full scan."""
        make_on_sale_listing(verified_user)
        make_on_sale_listing(verified_user)

        assert len(client.get(LIST_URL, {"page_size": 100000}).json()["results"]) == 2

    def test_a_rejection_reason_is_not_shown_to_strangers(self, client, verified_user):
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.REJECTED,
        )
        listing.rejection_reason = "Failure"
        listing.save()
        # Make it public so it appears in the browse list and the serializer is
        # actually asked for the field.
        Listing.objects.filter(pk=listing.pk).update(
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.ON_SALE,
        )

        body = client.get(LIST_URL).json()
        assert body["results"][0]["rejection_reason"] is None

    def test_the_seller_email_is_never_serialised(self, client, verified_user):
        make_on_sale_listing(verified_user)

        body = client.get(LIST_URL).json()
        assert "email" not in body["results"][0]["seller"]
        assert verified_user.email not in str(body)


class TestTheSellerFilterDoesNotWidenVisibility:
    def test_it_cannot_reach_a_banned_sellers_listing(self, client):
        banned = BannedUserFactory(verified=True)
        make_on_sale_listing(banned)

        body = client.get(LIST_URL, {"seller": banned.pk}).json()
        assert body["count"] == 0

    def test_it_cannot_reach_another_sellers_draft(self, client, verified_user):
        owner = UserFactory(verified=True)
        make_listing(owner, moderation_status=ModerationStatus.DRAFT)

        body = client.get(LIST_URL, {"seller": owner.pk}).json()
        assert body["count"] == 0

    def test_it_narrows_a_visible_set(self, client, verified_user):
        other = UserFactory(verified=True)
        make_on_sale_listing(verified_user)
        make_on_sale_listing(other)

        body = client.get(LIST_URL, {"seller": other.pk}).json()
        assert body["count"] == 1


class TestDetail:
    def test_a_public_listing_is_readable(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        response = client.get(detail_url(listing.pk))

        assert response.status_code == 200
        assert response.json()["id"] == str(listing.pk)

    def test_a_stranger_gets_a_404_for_a_draft(self, client, verified_user):
        """404, not 403: the answer must not distinguish "not yours" from "absent"."""
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        assert client.get(detail_url(draft.pk)).status_code == 404

    def test_a_missing_id_is_also_a_404(self, client):
        assert client.get(detail_url(uuid.uuid4())).status_code == 404

    def test_a_malformed_id_is_a_404_not_a_500(self, client):
        assert client.get("/api/v1/listings/not-a-uuid/").status_code == 404

    def test_a_seller_can_read_their_own_draft(self, auth_client, verified_user):
        draft = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        assert auth_client.get(detail_url(draft.pk)).status_code == 200

    def test_a_seller_sees_their_own_rejection_reason(self, auth_client, verified_user):
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.REJECTED,
        )
        listing.rejection_reason = "Photos do not match the description."
        listing.save()

        body = auth_client.get(detail_url(listing.pk)).json()
        assert body["rejection_reason"] == "Photos do not match the description."

    def test_an_operator_can_read_a_hidden_listing(self, staff_client, verified_user):
        listing = make_on_sale_listing(verified_user)
        listing.ops_hidden = True
        listing.ops_hidden_reason = "Reported"
        listing.ops_hidden_at = listing.created_at
        listing.save()

        assert staff_client.get(detail_url(listing.pk)).status_code == 200

    def test_the_images_carry_a_fetchable_url(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        upload = make_upload(verified_user)
        from campus_market_api.listings.tests.factories import make_image

        make_image(listing, upload)

        image = client.get(detail_url(listing.pk)).json()["images"][0]
        assert image["id"] == str(upload.pk)
        assert image["url"] == f"/api/v1/uploads/{upload.pk}/content/"


class TestCreate:
    def test_a_verified_active_user_creates_a_draft(self, auth_client, verified_user):
        response = post_listing(auth_client)

        assert response.status_code == 201, response.content
        body = response.json()
        assert body["moderation_status"] == ModerationStatus.DRAFT
        assert body["sale_status"] == SaleStatus.OFF_SHELF
        assert body["seller"]["id"] == verified_user.pk
        assert Listing.objects.filter(seller=verified_user).count() == 1

    def test_an_anonymous_caller_cannot_create(self, client):
        assert post_listing(client).status_code == 403

    def test_an_unverified_user_cannot_create(self, unverified_client):
        response = post_listing(unverified_client)

        assert response.status_code == 403
        assert response.json()["code"] == "email_not_verified"

    def test_a_banned_user_cannot_create(self, client):
        banned = BannedUserFactory(verified=True)
        assert banned.state == UserState.BANNED
        client.force_login(banned)

        response = post_listing(client)

        assert response.status_code == 403
        assert response.json()["code"] == "account_not_active"

    def test_a_client_cannot_set_the_status_columns(self, auth_client):
        """A writable status would be publishing without review."""
        response = post_listing(
            auth_client,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.ON_SALE,
            ops_hidden=True,
            content_version=99,
        )

        assert response.status_code == 201
        body = response.json()
        assert body["moderation_status"] == ModerationStatus.DRAFT
        assert body["sale_status"] == SaleStatus.OFF_SHELF
        assert Listing.objects.get(pk=body["id"]).content_version == 1

    def test_it_binds_given_images(self, auth_client, verified_user):
        uploads = [make_upload(verified_user) for _ in range(2)]

        response = post_listing(auth_client, images=[str(u.pk) for u in uploads])

        assert response.status_code == 201
        assert [image["id"] for image in response.json()["images"]] == [
            str(u.pk) for u in uploads
        ]

    def test_it_refuses_another_persons_image(self, auth_client):
        stranger = UserFactory(verified=True)
        upload = make_upload(stranger)

        response = post_listing(auth_client, images=[str(upload.pk)])

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_image"

    def test_a_blank_title_is_a_field_error(self, auth_client):
        response = post_listing(auth_client, title="   ")

        assert response.status_code == 400
        assert "title" in response.json()["fields"]

    def test_a_negative_price_is_a_field_error(self, auth_client):
        response = post_listing(auth_client, price_cents=-1)

        assert response.status_code == 400
        assert "price_cents" in response.json()["fields"]


class TestEdit:
    def test_the_owner_can_edit_a_draft(self, auth_client, verified_user):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        response = auth_client.patch(
            detail_url(listing.pk),
            data={"title": "A newer textbook"},
            content_type="application/json",
        )

        assert response.status_code == 200
        assert response.json()["title"] == "A newer textbook"

    def test_omitting_images_keeps_them_and_an_empty_list_clears_them(
        self,
        auth_client,
        verified_user,
    ):
        """``images`` absent and ``images: []`` are different requests.

        The field is not required, and the service binds images only when the
        key is present - so an edit that does not mention images cannot silently
        wipe the seller's photos. That is the behaviour a client wants on the
        edit form's "change the price" save, and the opposite of what a plain
        reading of ``PUT`` would suggest, so both halves are pinned here rather
        than left to be rediscovered.
        """
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.DRAFT,
        )
        give_images(listing, 2)
        assert listing.images.count() == 2

        kept = auth_client.patch(
            detail_url(listing.pk),
            data={"price_cents": 1900},
            content_type="application/json",
        )
        assert kept.status_code == 200
        assert len(kept.json()["images"]) == 2

        cleared = auth_client.patch(
            detail_url(listing.pk),
            data={"images": []},
            content_type="application/json",
        )
        assert cleared.status_code == 200
        assert cleared.json()["images"] == []
        assert listing.images.count() == 0

    def test_a_stranger_gets_a_404(self, auth_client, verified_user):
        other = UserFactory(verified=True)
        listing = make_listing(other, moderation_status=ModerationStatus.DRAFT)

        response = auth_client.patch(
            detail_url(listing.pk),
            data={"title": "Not mine"},
            content_type="application/json",
        )

        assert response.status_code == 404
        assert Listing.objects.get(pk=listing.pk).title != "Not mine"

    def test_editing_approved_content_demotes_it_to_pending(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_on_sale_listing(verified_user)

        response = auth_client.patch(
            detail_url(listing.pk),
            data={"price_cents": 1900},
            content_type="application/json",
        )

        assert response.status_code == 200
        body = response.json()
        assert body["moderation_status"] == ModerationStatus.PENDING
        assert body["sale_status"] == SaleStatus.OFF_SHELF

    def test_editing_a_pending_listing_is_refused_with_its_own_code(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_pending_listing(verified_user)

        response = auth_client.patch(
            detail_url(listing.pk),
            data={"title": "Changed under review"},
            content_type="application/json",
        )

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_transition"


class TestDelete:
    def test_the_owner_can_delete_a_draft(self, auth_client, verified_user):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        response = auth_client.delete(detail_url(listing.pk))

        assert response.status_code == 204
        assert not Listing.objects.filter(pk=listing.pk).exists()

    def test_a_pending_listing_cannot_be_deleted(self, auth_client, verified_user):
        listing = make_pending_listing(verified_user)

        response = auth_client.delete(detail_url(listing.pk))

        assert response.status_code == 400
        assert response.json()["code"] == "invalid_transition"
        assert Listing.objects.filter(pk=listing.pk).exists()


class TestStateActions:
    def test_submit_moves_a_draft_to_pending(self, auth_client, verified_user):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        give_images(listing)

        response = auth_client.post(f"{detail_url(listing.pk)}submit/")

        assert response.status_code == 200
        assert response.json()["moderation_status"] == ModerationStatus.PENDING

    def test_submit_without_an_image_is_refused_with_its_own_code(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        response = auth_client.post(f"{detail_url(listing.pk)}submit/")

        assert response.status_code == 400
        assert response.json()["code"] == "listing_incomplete"

    def test_withdraw_returns_a_submission_to_draft(self, auth_client, verified_user):
        listing = make_pending_listing(verified_user)

        response = auth_client.post(f"{detail_url(listing.pk)}withdraw/")

        assert response.status_code == 200
        assert response.json()["moderation_status"] == ModerationStatus.DRAFT

    def test_off_shelf_takes_a_listing_down(self, auth_client, verified_user):
        listing = make_on_sale_listing(verified_user)

        response = auth_client.post(f"{detail_url(listing.pk)}off-shelf/")

        assert response.status_code == 200
        assert response.json()["sale_status"] == SaleStatus.OFF_SHELF

    def test_a_stranger_cannot_drive_any_state_action(self, auth_client, verified_user):
        other = UserFactory(verified=True)
        listing = make_pending_listing(other)

        response = auth_client.post(f"{detail_url(listing.pk)}withdraw/")

        # 404 rather than 403: they cannot even see it.
        assert response.status_code == 404
        assert Listing.objects.get(pk=listing.pk).moderation_status == (
            ModerationStatus.PENDING
        )

    def test_the_actions_require_a_verified_account(
        self,
        unverified_client,
        verified_user,
    ):
        """Driving a listing is a trading action, unlike reading your own rows."""
        listing = make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)

        assert (
            unverified_client.post(f"{detail_url(listing.pk)}submit/").status_code
            == 403
        )


class TestFavourites:
    def test_a_listing_can_be_favourited_and_unfavourited(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_on_sale_listing(verified_user)
        url = f"{detail_url(listing.pk)}favorite/"

        assert auth_client.post(url).status_code == 204
        assert Favorite.objects.filter(user=verified_user, listing=listing).exists()
        assert auth_client.delete(url).status_code == 204
        assert not Favorite.objects.filter(user=verified_user, listing=listing).exists()

    def test_favouriting_twice_is_a_no_op(self, auth_client, verified_user):
        listing = make_on_sale_listing(verified_user)
        url = f"{detail_url(listing.pk)}favorite/"

        auth_client.post(url)
        assert auth_client.post(url).status_code == 204
        assert Favorite.objects.filter(user=verified_user, listing=listing).count() == 1

    def test_an_unverified_user_may_favourite(self, unverified_client, verified_user):
        """权限矩阵脚注 10: the gate is authentication plus an active account."""
        listing = make_on_sale_listing(verified_user)

        assert (
            unverified_client.post(f"{detail_url(listing.pk)}favorite/").status_code
            == 204
        )

    def test_a_banned_user_may_not_favourite(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        client.force_login(BannedUserFactory(verified=True))

        response = client.post(f"{detail_url(listing.pk)}favorite/")

        assert response.status_code == 403
        assert response.json()["code"] == "account_not_active"

    def test_an_anonymous_caller_may_not_favourite(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        assert client.post(f"{detail_url(listing.pk)}favorite/").status_code == 403

    def test_the_browse_list_reports_whether_it_is_favourited(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_on_sale_listing(verified_user)
        Favorite.objects.create(user=verified_user, listing=listing)

        body = auth_client.get(LIST_URL).json()
        assert body["results"][0]["is_favorite"] is True

    def test_an_anonymous_reader_sees_no_favourite_flag(self, client, verified_user):
        make_on_sale_listing(verified_user)
        assert client.get(LIST_URL).json()["results"][0]["is_favorite"] is False


class TestMyListings:
    def test_it_shows_the_callers_rows_at_any_state(self, auth_client, verified_user):
        make_listing(verified_user, moderation_status=ModerationStatus.DRAFT)
        make_pending_listing(verified_user)
        make_on_sale_listing(verified_user)
        make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )

        body = auth_client.get("/api/v1/mine/listings/").json()
        assert body["count"] == 4

    def test_it_shows_only_the_callers_rows(self, auth_client, verified_user):
        make_on_sale_listing(UserFactory(verified=True))

        body = auth_client.get("/api/v1/mine/listings/").json()
        assert body["count"] == 0

    def test_an_anonymous_caller_is_refused(self, client):
        assert client.get("/api/v1/mine/listings/").status_code == 403

    def test_an_unverified_seller_can_still_read_their_own_rows(
        self,
        unverified_client,
    ):
        """Reading your own listings is not a trading action.

        The account is the one the client signed in as, so an empty list would
        mean "you cannot see your own row", which is the thing being ruled out.
        """
        account = User.objects.get(pk=unverified_client.session["_auth_user_id"])
        make_listing(account, moderation_status=ModerationStatus.DRAFT)

        response = unverified_client.get("/api/v1/mine/listings/")

        assert response.status_code == 200
        assert response.json()["count"] == 1

    def test_it_does_not_carry_a_moderation_decision(self, auth_client):
        """The list is read-only; decisions are taken in the admin."""
        assert auth_client.post("/api/v1/mine/listings/").status_code == 405


class TestMyFavorites:
    def test_it_lists_favourites_that_are_still_readable(
        self,
        auth_client,
        verified_user,
    ):
        listing = make_on_sale_listing(verified_user)
        Favorite.objects.create(user=verified_user, listing=listing)

        body = auth_client.get("/api/v1/favorites/").json()
        assert body["count"] == 1
        assert body["results"][0]["is_favorite"] is True

    def test_a_hidden_favourite_drops_out_but_the_row_survives(
        self,
        auth_client,
        verified_user,
    ):
        """The card would be broken, so it is not shown - but the bookmark is
        kept, so the listing reappears if it becomes public again."""
        listing = make_on_sale_listing(verified_user)
        Favorite.objects.create(user=verified_user, listing=listing)
        Listing.objects.filter(pk=listing.pk).update(
            ops_hidden=True,
            ops_hidden_reason="Reported",
            ops_hidden_at=listing.created_at,
        )

        assert auth_client.get("/api/v1/favorites/").json()["count"] == 0
        assert Favorite.objects.filter(user=verified_user, listing=listing).exists()

    def test_an_off_shelf_favourite_drops_out(self, auth_client, verified_user):
        listing = make_on_sale_listing(verified_user)
        Favorite.objects.create(user=verified_user, listing=listing)
        Listing.objects.filter(pk=listing.pk).update(sale_status=SaleStatus.OFF_SHELF)

        assert auth_client.get("/api/v1/favorites/").json()["count"] == 0

    def test_a_sold_favourite_is_still_listed(self, auth_client, verified_user):
        """SOLD is readable, so the buyer can find what they bought."""
        listing = make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )
        Favorite.objects.create(user=verified_user, listing=listing)

        assert auth_client.get("/api/v1/favorites/").json()["count"] == 1

    def test_an_anonymous_caller_is_refused(self, client):
        assert client.get("/api/v1/favorites/").status_code == 403

    def test_a_banned_user_is_refused(self, client, verified_user):
        client.force_login(BannedUserFactory(verified=True))
        assert client.get("/api/v1/favorites/").status_code == 403


class TestCategories:
    def test_the_endpoint_is_public(self, client):
        make_category("Books")
        response = client.get("/api/v1/categories/")

        assert response.status_code == 200
        assert set(response.json()[0]) == {"id", "name"}

    def test_it_is_not_paginated(self, client):
        """The contract fixes the shape as a flat list."""
        make_category("Books")
        make_category("Electronics")

        assert isinstance(client.get("/api/v1/categories/").json(), list)

    def test_inactive_categories_are_hidden(self, client):
        from campus_market_api.listings.models import Category

        Category.objects.create(name="Closed", is_active=False)
        names = [row["name"] for row in client.get("/api/v1/categories/").json()]
        assert "Closed" not in names

    def test_it_is_ordered_by_sort_order(self, client):
        """Asserted relative to the seeded categories, not against the whole list.

        The seed migration installs a real category set, so a literal expected
        list would be a second copy of it that has to be updated in lockstep.
        """
        from campus_market_api.listings.models import Category

        Category.objects.create(name="Second", sort_order=900)
        Category.objects.create(name="First", sort_order=800)

        names = [row["name"] for row in client.get("/api/v1/categories/").json()]
        assert names.index("First") < names.index("Second")
        assert names.index("Second") == len(names) - 1

    def test_it_is_read_only(self, client):
        assert client.post("/api/v1/categories/", data={}).status_code == 405


class TestNoModerationEndpointUnderTheAPIPrefix:
    def test_an_approve_route_does_not_exist(self, staff_client, verified_user):
        """The second decision path the design forbids.

        Moderation belongs in the admin, where mandatory TOTP and the
        reviewed_by/reviewed_at audit trail live.
        """
        listing = make_pending_listing(verified_user)

        response = staff_client.post(f"{detail_url(listing.pk)}approve/")

        assert response.status_code == 404
        assert Listing.objects.get(pk=listing.pk).moderation_status == (
            ModerationStatus.PENDING
        )

    def test_a_staff_account_does_not_get_a_wider_browse_list(
        self,
        staff_client,
        verified_user,
    ):
        """The documented non-exception: operators use the moderation views."""
        make_listing(
            verified_user,
            moderation_status=ModerationStatus.APPROVED,
            sale_status=SaleStatus.SOLD,
        )

        assert staff_client.get(LIST_URL).json()["count"] == 0


class TestTheSellerAsTheClientSeesThem:
    def test_the_nickname_is_the_display_name(self, client, verified_user):
        listing = make_on_sale_listing(verified_user)
        body = client.get(detail_url(listing.pk)).json()

        assert body["seller"]["nickname"] == verified_user.display_name
        assert body["seller"]["id"] == verified_user.pk
