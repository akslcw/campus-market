"""The one question the listing domain has to ask the order domain.

INV-1/INV-2: a listing has at most one *exclusive slot*, and the slot is only
ever held by an order that has been accepted. Listings cannot see the orders
app (it does not exist yet), so this module is the seam.

The seam is deliberately loud. If an ``orders`` app is installed and its
``Order`` model has no ``holds_slot`` field, this module raises instead of
answering "no order holds a slot". A quiet ``False`` here would be the worst
possible failure: every "is this listing free?" check would say yes, sellers
could take an off-shelf action on a reserved listing, and R2's recompute would
write ``ON_SALE`` over a listing another order is holding.
"""

from __future__ import annotations

from django.apps import apps as django_apps
from django.conf import settings


class OrdersIntegrationMissing(RuntimeError):  # noqa: N818 - it names what is missing
    """The orders app is installed but does not expose ``holds_slot``.

    Not raised when orders are simply absent - that is a supported build (see
    ``get_order_model``). This is the narrower case of an app that *is*
    installed and cannot answer the question, where guessing "nothing is held"
    would be a silent correctness failure.
    """


def orders_app_label() -> str:
    return settings.CAMPUS_ORDERS_APP.rsplit(".", 1)[-1]


def get_order_model():
    """The ``Order`` model, or ``None`` while the orders app is absent."""
    try:
        return django_apps.get_model(orders_app_label(), "Order")
    except LookupError:
        return None


def is_orders_installed() -> bool:
    return get_order_model() is not None


def _require_contract(model):
    """Refuse a model that cannot answer the slot question.

    Both entry points go through here so neither can be fixed to accept a
    partial model on its own - a batch helper that skipped this would answer
    "nothing is held" with an opaque ``FieldError`` instead of the named
    refusal, which is the quiet-``False`` failure this module exists to avoid.
    """
    # ``model._meta`` is Django's documented introspection API - there is no
    # public way to ask a model for its fields or its label, and this module's
    # whole job is to inspect a model it did not define.
    field_names = {field.name for field in model._meta.get_fields()}  # noqa: SLF001
    if "holds_slot" not in field_names or "listing" not in field_names:
        raise OrdersIntegrationMissing(
            f"{model._meta.label} does not expose the (listing, holds_slot) "  # noqa: SLF001
            "contract that INV-1/INV-2 require; refusing to assume no order "
            "holds a slot.",
        )


def slot_holder_queryset(listing_id):
    """QuerySet of live orders holding ``listing_id``'s exclusive slot."""
    model = get_order_model()
    if model is None:
        # Orders do not exist in this build, so nothing can hold a slot. This
        # is a statement about the build, not a guess about the data.
        return None
    _require_contract(model)
    # ``_default_manager`` rather than ``objects``: this model is reached
    # through the app registry, so its manager may have been renamed. Django
    # documents ``_default_manager`` for exactly this case.
    return model._default_manager.filter(  # noqa: SLF001
        listing_id=listing_id,
        holds_slot=True,
    )


def slot_held_by_other(listing_id, *, exclude_order_id=None) -> bool:
    """Is ``listing_id``'s slot held by an order other than ``exclude_order_id``?"""
    queryset = slot_holder_queryset(listing_id)
    if queryset is None:
        return False
    if exclude_order_id is not None:
        queryset = queryset.exclude(pk=exclude_order_id)
    return queryset.exists()


def holdable_listing_ids(listing_ids):
    """Subset of ``listing_ids`` with no slot holder.

    Used to build querysets that must not offer an action on a held listing
    (``R3``) without one query per listing.
    """
    listing_ids = list(listing_ids)
    if not listing_ids:
        return set(listing_ids)
    model = get_order_model()
    if model is None:
        return set(listing_ids)
    _require_contract(model)
    held = set(
        # Same reason as ``slot_holder_queryset`` above.
        model._default_manager.filter(  # noqa: SLF001
            listing_id__in=listing_ids,
            holds_slot=True,
        ).values_list("listing_id", flat=True),
    )
    return {listing_id for listing_id in listing_ids if listing_id not in held}
