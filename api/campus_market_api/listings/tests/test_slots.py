"""The seam to a domain that does not exist yet.

Listings ask the order domain exactly one question: is this listing's exclusive
slot held? The orders app is absent in this build, so the answer is "no" - but
the *reason* matters. "No, because there is no orders app" is a fact about the
build and stays true until orders lands. "No, because I could not find the
field" is a bug that would silently let sellers act on reserved listings, so the
module raises instead.

These tests pin both halves, because the dangerous regression is not a crash -
it is the seam quietly answering ``False`` for the wrong reason.
"""

from __future__ import annotations

import pytest
from django.test import override_settings

from campus_market_api.listings import slots
from campus_market_api.listings.tests.factories import make_on_sale_listing

pytestmark = pytest.mark.django_db


class TestWithoutAnOrdersApp:
    def test_there_is_no_order_model_in_this_build(self):
        """Stated as a fact about the build, not assumed by the tests below."""
        assert slots.is_orders_installed() is False
        assert slots.get_order_model() is None

    def test_nothing_holds_a_slot(self, verified_user):
        listing = make_on_sale_listing(verified_user)
        assert slots.slot_held_by_other(listing.pk) is False

    def test_an_excluded_order_id_is_accepted_and_still_false(self, verified_user):
        """The signature is exercised so adding orders changes this file loudly."""
        listing = make_on_sale_listing(verified_user)
        assert slots.slot_held_by_other(listing.pk, exclude_order_id=1) is False

    def test_every_listing_is_holdable(self, verified_user):
        first = make_on_sale_listing(verified_user)
        second = make_on_sale_listing(verified_user)

        assert slots.holdable_listing_ids([first.pk, second.pk]) == {
            first.pk,
            second.pk,
        }

    def test_an_empty_input_needs_no_query(self):
        assert slots.holdable_listing_ids([]) == set()


class TestWhenOrdersArrivesWithoutTheContract:
    """The failure mode: a model that looks like an order but is not one."""

    def test_a_missing_holds_slot_field_raises(self, verified_user, monkeypatch):
        """A quiet ``False`` here is the worst available answer.

        Every "is this listing free?" check would say yes, so a seller could
        take an off-shelf action on a listing an accepted order is holding, and
        R2's recompute would write ``ON_SALE`` over it.
        """
        listing = make_on_sale_listing(verified_user)
        monkeypatch.setattr(
            slots,
            "get_order_model",
            lambda: _OrderModel(has_slot=False),
        )

        with pytest.raises(slots.OrdersIntegrationMissing):
            slots.slot_held_by_other(listing.pk)

    def test_a_missing_listing_field_raises(self, verified_user, monkeypatch):
        listing = make_on_sale_listing(verified_user)
        monkeypatch.setattr(
            slots,
            "get_order_model",
            lambda: _OrderModel(has_slot=True, has_listing=False),
        )

        with pytest.raises(slots.OrdersIntegrationMissing):
            slots.holdable_listing_ids([listing.pk])

    def test_the_batch_helper_raises_on_the_same_broken_model(self, monkeypatch):
        """Both entry points share the guard, so neither can be fixed alone."""
        monkeypatch.setattr(
            slots,
            "get_order_model",
            lambda: _OrderModel(has_slot=False),
        )

        with pytest.raises(slots.OrdersIntegrationMissing):
            slots.holdable_listing_ids([1])


class TestTheConfiguredAppLabel:
    def test_the_label_comes_from_settings(self):
        """The seam is pointed at by settings, not by a hard-coded module name."""
        assert slots.orders_app_label()

    @override_settings(CAMPUS_ORDERS_APP="somewhere.else.orders")
    def test_changing_the_setting_changes_the_lookup(self):
        assert slots.orders_app_label() == "orders"
        # Still absent under the new label, so the build fact is unchanged.
        assert slots.get_order_model() is None


class _OrderModel:
    """Stand-in for an ``Order`` model that does not satisfy the contract."""

    class _Meta:
        label = "orders.Order"

        def __init__(self, *, has_slot: bool, has_listing: bool) -> None:
            self._has_slot = has_slot
            self._has_listing = has_listing

        def get_fields(self):
            fields = [type("F", (), {"name": "id"})()]
            if self._has_slot:
                fields.append(type("F", (), {"name": "holds_slot"})())
            if self._has_listing:
                fields.append(type("F", (), {"name": "listing"})())
            return fields

    def __init__(self, *, has_slot: bool, has_listing: bool = True) -> None:
        self._meta = self._Meta(has_slot=has_slot, has_listing=has_listing)
