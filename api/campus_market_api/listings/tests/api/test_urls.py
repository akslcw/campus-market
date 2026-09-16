"""The URL surface, pinned.

These are the strings a generated client is built from, so they are asserted
literally rather than only through reverse - a rename that kept reverse working
would still break every caller compiled against the old path.
"""

from __future__ import annotations

import pytest
from django.urls import resolve
from django.urls import reverse


def test_the_browse_list_is_where_the_contract_says():
    assert reverse("api_v1:listings:listing-list") == "/api/v1/listings/"


def test_the_detail_route_is_where_the_contract_says():
    import uuid

    listing_id = uuid.uuid4()
    assert (
        reverse("api_v1:listings:listing-detail", kwargs={"pk": listing_id})
        == f"/api/v1/listings/{listing_id}/"
    )


@pytest.mark.parametrize(
    ("name", "suffix"),
    [
        ("listing-submit", "submit"),
        ("listing-withdraw", "withdraw"),
        ("listing-off-shelf", "off-shelf"),
        ("listing-favorite", "favorite"),
    ],
)
def test_the_state_actions_live_under_the_listing(name, suffix):
    import uuid

    listing_id = uuid.uuid4()
    assert reverse(f"api_v1:listings:{name}", kwargs={"pk": listing_id}) == (
        f"/api/v1/listings/{listing_id}/{suffix}/"
    )


def test_the_categories_endpoint_is_public_and_flat():
    assert reverse("api_v1:listings:category-list") == "/api/v1/categories/"


def test_the_two_personal_collections():
    assert reverse("api_v1:listings:my-listings") == "/api/v1/mine/listings/"
    assert reverse("api_v1:listings:my-favorites") == "/api/v1/favorites/"


def test_there_is_no_moderation_endpoint_under_api_v1():
    """Moderation is taken in the admin, where TOTP and the audit trail are.

    An ``/approve/`` action here would be a second decision path that skipped
    both, so the route must not exist rather than merely be permission-guarded.
    """
    from django.urls import NoReverseMatch

    for name in ("listing-approve", "listing-reject", "listing-hide"):
        with pytest.raises(NoReverseMatch):
            reverse(f"api_v1:listings:{name}", kwargs={"pk": 1})


def test_the_list_route_resolves_to_the_viewset():
    match = resolve("/api/v1/listings/")
    assert match.func.cls.__name__ == "ListingViewSet"
    assert match.url_name == "listing-list"


def test_everything_sits_under_one_versioned_prefix():
    for name, kwargs in [
        ("api_v1:listings:listing-list", {}),
        ("api_v1:listings:category-list", {}),
        ("api_v1:listings:my-listings", {}),
        ("api_v1:listings:my-favorites", {}),
    ]:
        assert reverse(name, kwargs=kwargs).startswith("/api/v1/")
