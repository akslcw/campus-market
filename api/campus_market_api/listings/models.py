"""Listings: two orthogonal axes plus an operator visibility switch.

DOMAIN_DESIGN.md sections 4.2 and 5. The shape of this model is the whole
point, so it is worth restating why it is not the obvious shape:

* **Moderation and sale are two columns, not one status enum.** A single enum
  cannot express "approved content that the seller has taken off the shelf"
  without inventing states for every combination, and every combination that is
  not expressible becomes a state that some code path will forget to handle.
* **Operator hiding is a third, orthogonal flag.** If "taken down by an
  operator" were written on the sale axis it would erase ``SOLD`` - the record
  that a sale happened - and the "restore after an order ends" rule would put
  an operator-hidden listing back in front of the public. Both are ruled out by
  LIST-4/LIST-5.
* **``ck_listings_approved_to_list`` ties the axes together** in the only
  direction that is universally true: content that has not been approved is
  never on sale. Everything that moves a listing back to ``DRAFT``/``PENDING``/
  ``REJECTED`` therefore has to reset the sale axis, and that is enforced by
  the database rather than remembered by each code path.

The remaining rules - R1/R2/R3, the review guards, LIST-1..LIST-7 - are state
transitions, which SQL cannot express; they live in ``services.py`` and are
exercised by the tests.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_LISTING_IMAGES = 9
MAX_IMAGE_POSITION = MAX_LISTING_IMAGES - 1


class Category(models.Model):
    """A flat, operator-curated browse category.

    Deliberately not a tree: the contract exposes ``GET /api/v1/categories/``
    as a flat ``[{id,name}]``, and a campus marketplace has a handful of
    categories. A hierarchy can be added later behind the same response shape.
    """

    name = models.CharField(_("name"), max_length=32, unique=True)
    sort_order = models.PositiveSmallIntegerField(_("sort order"), default=0)
    is_active = models.BooleanField(_("active"), default=True, db_index=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class ListingCondition(models.TextChoices):
    BRAND_NEW = "BRAND_NEW", _("Brand new")
    LIKE_NEW = "LIKE_NEW", _("Like new")
    GOOD = "GOOD", _("Good")
    FAIR = "FAIR", _("Fair")
    WORN = "WORN", _("Worn")


class ModerationStatus(models.TextChoices):
    DRAFT = "DRAFT", _("Draft")
    PENDING = "PENDING", _("Pending review")
    APPROVED = "APPROVED", _("Approved")
    REJECTED = "REJECTED", _("Rejected")


class SaleStatus(models.TextChoices):
    OFF_SHELF = "OFF_SHELF", _("Off shelf")
    ON_SALE = "ON_SALE", _("On sale")
    RESERVED = "RESERVED", _("Reserved")
    SOLD = "SOLD", _("Sold")


class Listing(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("seller"),
        related_name="listings",
        on_delete=models.PROTECT,
    )
    category = models.ForeignKey(
        Category,
        verbose_name=_("category"),
        related_name="listings",
        on_delete=models.PROTECT,
    )
    title = models.CharField(_("title"), max_length=120)
    description = models.TextField(_("description"))
    # Integer cents. INV-4: money is never a float.
    price_cents = models.IntegerField(_("price (cents)"))
    condition = models.CharField(
        _("condition"),
        max_length=16,
        choices=ListingCondition.choices,
    )

    # Axis 1: content moderation. Never encodes on/off-shelf.
    moderation_status = models.CharField(
        _("moderation status"),
        max_length=16,
        choices=ModerationStatus.choices,
        default=ModerationStatus.DRAFT,
        db_index=True,
    )
    # Axis 2: sale lifecycle. Written by the listing services and, later, by the
    # order services. There is no endpoint that lets a seller set it directly.
    sale_status = models.CharField(
        _("sale status"),
        max_length=16,
        choices=SaleStatus.choices,
        default=SaleStatus.OFF_SHELF,
        db_index=True,
    )
    # Orthogonal to both axes: an operator switch that hides a listing without
    # touching the sale axis, so SOLD is never erased (LIST-5).
    ops_hidden = models.BooleanField(
        _("hidden by operator"),
        default=False,
        db_index=True,
    )
    ops_hidden_reason = models.TextField(_("hide reason"), blank=True, default="")
    ops_hidden_at = models.DateTimeField(_("hidden at"), null=True, blank=True)
    ops_hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("hidden by"),
        related_name="ops_hidden_listings",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    # Owner/staff only; never serialised to anyone else (contract).
    rejection_reason = models.TextField(_("rejection reason"), blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("reviewed by"),
        related_name="reviewed_listings",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    reviewed_at = models.DateTimeField(_("reviewed at"), null=True, blank=True)
    # Bumped on every edit. A review decision carries the version the operator
    # actually looked at, so a decision taken on stale content cannot land.
    content_version = models.PositiveIntegerField(_("content version"), default=1)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("listing")
        verbose_name_plural = _("listings")
        ordering = ["-created_at"]
        indexes = [
            # Default browse list: newest first among browsable sale statuses.
            models.Index(
                fields=["sale_status", "-created_at"],
                name="ix_listings_sale_created",
            ),
            # Seller's own listings, and the moderation queue.
            models.Index(
                fields=["moderation_status", "-created_at"],
                name="ix_listings_mod_created",
            ),
            models.Index(
                fields=["seller", "-created_at"],
                name="ix_listings_seller_created",
            ),
            models.Index(
                fields=["category", "-created_at"],
                name="ix_listings_cat_created",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price_cents__gte=0),
                name="ck_listings_price_non_negative",
            ),
            # LIST-1: unapproved content is never on sale. This is what makes
            # "enter PENDING" reset the sale axis, and what makes a seller's
            # re-listing impossible without going through review (LIST-6).
            models.CheckConstraint(
                condition=models.Q(moderation_status="APPROVED")
                | models.Q(sale_status="OFF_SHELF"),
                name="ck_listings_approved_to_list",
            ),
            # The operator switch is all-or-nothing: a hidden listing must say
            # why and when, an unhidden one must not claim either.
            # Slightly stricter than DOMAIN_DESIGN 4.2, which requires the
            # reason to be non-NULL: an empty string is non-NULL in SQL, so
            # the literal rule would accept a hidden listing with no reason.
            # Hiding without a reason is exactly what the operator audit trail
            # exists to prevent, so the constraint requires text.
            models.CheckConstraint(
                condition=(
                    models.Q(
                        ops_hidden=False,
                        ops_hidden_reason="",
                        ops_hidden_at__isnull=True,
                    )
                    | (
                        models.Q(ops_hidden=True, ops_hidden_at__isnull=False)
                        & ~models.Q(ops_hidden_reason="")
                    )
                ),
                name="ck_listings_ops_hidden",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.moderation_status}/{self.sale_status})"

    @property
    def is_publicly_visible(self) -> bool:
        # ``visibility`` imports this module, so the direction has to be
        # resolved at call time rather than at import time.
        from .visibility import publicly_visible  # noqa: PLC0415

        return publicly_visible(self)


class ListingImage(models.Model):
    """One upload bound to one listing at one position.

    ``upload`` is unique because an upload is a single stored file: binding the
    same file to two listings would make "who owns this image" ambiguous and
    would let deleting one listing's reference orphan a file the other still
    shows.
    """

    listing = models.ForeignKey(
        Listing,
        verbose_name=_("listing"),
        related_name="images",
        on_delete=models.CASCADE,
    )
    upload = models.ForeignKey(
        "uploads.Upload",
        verbose_name=_("upload"),
        related_name="listing_images",
        # RESTRICT, never CASCADE: the upload cleanup path must not be able to
        # take an image out from under a live listing (DOMAIN_DESIGN 12.1).
        on_delete=models.RESTRICT,
    )
    position = models.PositiveSmallIntegerField(_("position"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("listing image")
        verbose_name_plural = _("listing images")
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["upload"],
                name="uq_listing_images_upload",
            ),
            models.UniqueConstraint(
                fields=["listing", "position"],
                name="uq_listing_images_listing_position",
            ),
            # At most 9 images per listing, enforced by the database rather
            # than by counting in Python and hoping.
            models.CheckConstraint(
                condition=models.Q(position__gte=0, position__lte=MAX_IMAGE_POSITION),
                name="ck_listing_images_position_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.listing_id}#{self.position}"


class Favorite(models.Model):
    """A private bookmark. Physical delete on removal (DOMAIN_DESIGN 4.2)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        related_name="favorites",
        on_delete=models.CASCADE,
    )
    listing = models.ForeignKey(
        Listing,
        verbose_name=_("listing"),
        related_name="favorited_by",
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("favorite")
        verbose_name_plural = _("favorites")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "listing"],
                name="uq_favorites_user_listing",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} -> {self.listing_id}"
