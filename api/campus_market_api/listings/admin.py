"""Moderation back office.

This is the operator's review console and the only place a moderation decision
is taken. It deliberately does **not** expose ``moderation_status`` or
``sale_status`` as editable fields. Those columns are written by
``services.approve_listing`` / ``reject_listing`` / ``hide_listing``, which
apply the state and version guards and fill in reviewed_by/reviewed_at. An
editable status dropdown would be exactly the back-office bypass the project
forbids: it would let an operator approve a listing the seller withdrew a
second ago, and it would leave no record of who decided what.

So the change form is read-only, and the decisions are buttons.
"""

from __future__ import annotations

from django.contrib import admin
from django.contrib import messages
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.admin import TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter
from unfold.contrib.filters.admin import RangeDateTimeFilter
from unfold.decorators import action
from unfold.decorators import display
from unfold.forms import BaseDialogForm

from .forms import ReasonDialogForm
from .models import Category
from .models import Listing
from .models import ListingImage
from .models import ModerationStatus
from .models import SaleStatus
from .services import ListingActionDenied
from .services import approve_listing
from .services import hide_listing
from .services import reject_listing
from .services import unhide_listing


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ["name", "sort_order", "is_active", "listing_count"]
    list_editable = ["sort_order", "is_active"]
    search_fields = ["name"]
    ordering = ["sort_order", "id"]

    @display(description=_("listings"))
    def listing_count(self, obj: Category) -> int:
        return obj.listings.count()


class ListingImageInline(TabularInline):
    model = ListingImage
    extra = 0
    fields = ["position", "upload", "created_at"]
    readonly_fields = ["position", "upload", "created_at"]
    ordering = ["position"]
    tab = False

    def has_add_permission(self, request, obj=None) -> bool:
        # Images are bound through the listing API, which checks the uploader's
        # ownership and the upload's state; a row added here would skip both.
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Listing)
class ListingAdmin(ModelAdmin):
    list_display = [
        "title",
        "seller",
        "category",
        "price_display",
        "moderation_badge",
        "sale_badge",
        "hidden_badge",
        "content_version",
        "created_at",
    ]
    list_filter = [
        ("moderation_status", ChoicesDropdownFilter),
        ("sale_status", ChoicesDropdownFilter),
        "ops_hidden",
        ("created_at", RangeDateTimeFilter),
        "category",
    ]
    search_fields = ["title", "description", "id", "seller__email", "seller__nickname"]
    ordering = ["-created_at"]
    date_hierarchy = "created_at"
    list_select_related = ["seller", "category", "reviewed_by", "ops_hidden_by"]
    list_per_page = 50
    inlines = [ListingImageInline]
    actions = ["approve_selected"]
    actions_detail = ["approve_one", "reject_one", "hide_one", "unhide_one"]

    readonly_fields = [
        "id",
        "seller",
        "title",
        "description",
        "price_cents",
        "category",
        "condition",
        "moderation_status",
        "sale_status",
        "content_version",
        "rejection_reason",
        "reviewed_by",
        "reviewed_at",
        "ops_hidden",
        "ops_hidden_reason",
        "ops_hidden_at",
        "ops_hidden_by",
        "created_at",
        "updated_at",
        "images_preview",
    ]
    fieldsets = (
        (None, {"fields": ("id", "seller", "created_at", "updated_at")}),
        (
            _("Content"),
            {
                "fields": (
                    "title",
                    "description",
                    "price_cents",
                    "category",
                    "condition",
                ),
            },
        ),
        (_("Images"), {"fields": ("images_preview",)}),
        (
            _("Review (decisions are taken with the buttons, not by editing)"),
            {
                "fields": (
                    "moderation_status",
                    "sale_status",
                    "content_version",
                    "reviewed_by",
                    "reviewed_at",
                    "rejection_reason",
                ),
            },
        ),
        (
            _("Operator visibility"),
            {
                "fields": (
                    "ops_hidden",
                    "ops_hidden_reason",
                    "ops_hidden_at",
                    "ops_hidden_by",
                ),
            },
        ),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("images")

    # -- columns ----------------------------------------------------------- #

    @display(description=_("price"))
    def price_display(self, obj: Listing) -> str:
        return f"CNY {obj.price_cents / 100:.2f}"

    @display(
        description=_("moderation"),
        ordering="moderation_status",
        label={
            ModerationStatus.DRAFT: "info",
            ModerationStatus.PENDING: "warning",
            ModerationStatus.APPROVED: "success",
            ModerationStatus.REJECTED: "danger",
        },
    )
    def moderation_badge(self, obj: Listing) -> str:
        return obj.moderation_status

    @display(
        description=_("sale"),
        ordering="sale_status",
        label={
            SaleStatus.OFF_SHELF: "info",
            SaleStatus.ON_SALE: "success",
            SaleStatus.RESERVED: "warning",
            SaleStatus.SOLD: "default",
        },
    )
    def sale_badge(self, obj: Listing) -> str:
        return obj.sale_status

    @display(description=_("hidden"), boolean=True)
    def hidden_badge(self, obj: Listing) -> bool:
        return obj.ops_hidden

    @display(description=_("images"))
    def images_preview(self, obj: Listing) -> str:
        if obj is None or not obj.pk:
            return "-"
        # Thumbnails come from the authenticated content endpoint, which is the
        # only read path for uploads - the admin must not grow a second one.
        images = list(obj.images.all())
        if not images:
            return "-"
        return format_html_join(
            "",
            '<a href="{}" target="_blank" rel="noopener noreferrer">'
            '<img src="{}" style="height:120px;margin-right:6px;border-radius:4px" />'
            "</a>",
            (
                (
                    reverse(
                        "api_v1:uploads:upload-content",
                        kwargs={"pk": image.upload_id},
                    ),
                )
                * 2
                for image in images
            ),
        )

    # -- permissions ------------------------------------------------------- #

    def has_add_permission(self, request) -> bool:
        # Listings are created by their seller through the API. One created
        # here would have no seller who agreed to publish it.
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def has_moderate_permission(self, request, obj=None) -> bool:
        """Who may take a moderation decision.

        ``obj`` is accepted and ignored: Unfold calls this as
        ``(request, object_id)`` for the detail actions and ``(request)`` for
        the bulk one, and a two-argument-only signature makes every moderation
        button raise ``TypeError`` behind a 500.
        """
        return bool(request.user.is_staff and request.user.is_active)

    # -- actions ----------------------------------------------------------- #

    def _decide(self, request, listing, service, **kwargs):
        """Run one domain service, reporting its refusal instead of crashing."""
        try:
            service(
                listing_id=listing.pk,
                ops=request.user,
                **kwargs,
            )
        except ListingActionDenied as exc:
            self.message_user(
                request,
                _('Not applied to "%(title)s": %(why)s')
                % {"title": listing.title, "why": exc.detail},
                level=messages.WARNING,
            )
            return False
        self.message_user(
            request,
            _('Applied to "%(title)s".') % {"title": listing.title},
        )
        return True

    @action(description=_("Approve selected"), permissions=["moderate"])
    def approve_selected(self, request, queryset):
        """Bulk approve. The version guard is read from the row at click time."""
        for listing in queryset:
            self._decide(
                request,
                listing,
                approve_listing,
                reviewed_version=listing.content_version,
            )

    @action(
        description=_("Approve this listing"),
        permissions=["moderate"],
        url_path="approve",
    )
    def approve_one(self, request, object_id=None):
        listing = get_object_or_404(Listing, pk=object_id)
        self._decide(
            request,
            listing,
            approve_listing,
            reviewed_version=listing.content_version,
        )
        return self._back_to(listing)

    @action(
        description=_("Reject this listing"),
        permissions=["moderate"],
        url_path="reject",
        dialog={
            "title": _("Reject listing"),
            "description": _(
                "The seller sees this reason. They must edit and resubmit.",
            ),
            "form_class": ReasonDialogForm,
            "form_submit_text": _("Reject"),
        },
    )
    def reject_one(self, request, form, object_id=None):
        listing = get_object_or_404(Listing, pk=object_id)
        self._decide(
            request,
            listing,
            reject_listing,
            reason=form.cleaned_data["reason"],
            reviewed_version=listing.content_version,
        )
        return self._back_to(listing)

    @action(
        description=_("Hide from the public"),
        permissions=["moderate"],
        url_path="hide",
        dialog={
            "title": _("Hide listing"),
            "description": _(
                "The listing is removed from public view without changing the "
                "sale record. Use this when something must come down now.",
            ),
            "form_class": ReasonDialogForm,
            "form_submit_text": _("Hide"),
        },
    )
    def hide_one(self, request, form, object_id=None):
        listing = get_object_or_404(Listing, pk=object_id)
        self._decide(request, listing, hide_listing, reason=form.cleaned_data["reason"])
        return self._back_to(listing)

    @action(
        description=_("Stop hiding this listing"),
        permissions=["moderate"],
        url_path="unhide",
        dialog={
            "title": _("Unhide listing"),
            "form_class": BaseDialogForm,
            "form_submit_text": _("Unhide"),
        },
    )
    def unhide_one(self, request, form, object_id=None):
        listing = get_object_or_404(Listing, pk=object_id)
        self._decide(request, listing, unhide_listing)
        return self._back_to(listing)

    def _back_to(self, listing):
        return HttpResponseRedirect(
            reverse(
                "admin:listings_listing_change",
                args=[listing.pk],
            ),
        )
