"""Admin for uploads: look, do not touch.

Uploads are immutable once written: the file's bytes, mime, size and hash are
the server's own record of what was received. Letting an operator edit them
would destroy exactly the properties that make the record useful during an
abuse investigation, so every field is read-only and creating rows by hand is
refused.
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import ChoicesDropdownFilter
from unfold.contrib.filters.admin import RangeDateTimeFilter

from .models import Upload


@admin.register(Upload)
class UploadAdmin(ModelAdmin):
    list_display = [
        "id",
        "owner",
        "kind",
        "status",
        "mime",
        "byte_size",
        "dimensions",
        "created_at",
        "preview_link",
    ]
    list_filter = [
        ("status", ChoicesDropdownFilter),
        ("kind", ChoicesDropdownFilter),
        ("created_at", RangeDateTimeFilter),
    ]
    search_fields = ["id", "owner__email", "owner__nickname", "sha256"]
    ordering = ["-created_at"]
    date_hierarchy = "created_at"
    list_select_related = ["owner"]
    readonly_fields = [
        "id",
        "owner",
        "kind",
        "status",
        "storage_key",
        "mime",
        "bytes",
        "width",
        "height",
        "sha256",
        "created_at",
        "bound_at",
        "orphaned_at",
        "preview_link",
    ]
    fieldsets = (
        (None, {"fields": ("id", "owner", "kind", "status")}),
        (
            _("Stored file"),
            {"fields": ("preview_link", "storage_key", "mime", "bytes")},
        ),
        (_("Decoded geometry"), {"fields": ("width", "height", "sha256")}),
        (_("Lifecycle"), {"fields": ("created_at", "bound_at", "orphaned_at")}),
    )

    @admin.display(description=_("size"))
    def byte_size(self, obj: Upload) -> str:
        return f"{obj.bytes / 1024:.1f} KiB"

    @admin.display(description=_("dimensions"))
    def dimensions(self, obj: Upload) -> str:
        return f"{obj.width}x{obj.height}"

    @admin.display(description=_("preview"))
    def preview_link(self, obj: Upload) -> str:
        # The content endpoint is what enforces "who may read this" - the admin
        # deliberately has no second, weaker read path of its own.
        url = reverse("api_v1:uploads:upload-content", kwargs={"pk": obj.pk})
        return format_html(
            '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>',
            url,
            _("Open original"),
        )

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        # Deleting here would remove the file outside the reference-checked
        # cleanup path; operators mark accounts instead.
        return False
