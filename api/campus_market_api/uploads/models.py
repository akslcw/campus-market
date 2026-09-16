"""Uploads: private image files with server-resolved ownership.

Design notes (DOMAIN_DESIGN.md sections 4.3 and 12):

* ``storage_key`` is a random, unguessable path and is **never** returned by
  the API. The client only ever sees the upload's UUID and asks for it through
  an authenticated view.
* ``mime``/``bytes``/``width``/``height`` are written from the server's own
  decode of the received bytes. A client-declared content type is never
  trusted or stored.
* ``status`` moves ``UNBOUND`` -> ``BOUND`` exactly when a reference is written
  in the same transaction. A row is only eligible for deletion while it has no
  reference at all.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class UploadKind(models.TextChoices):
    LISTING = "LISTING", _("Listing image")
    CHAT = "CHAT", _("Chat attachment")
    EVIDENCE = "EVIDENCE", _("Report evidence")


class UploadStatus(models.TextChoices):
    UNBOUND = "UNBOUND", _("Not bound to anything yet")
    BOUND = "BOUND", _("Bound to a resource")
    ORPHAN = "ORPHAN", _("Released, awaiting cleanup")


class Upload(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("owner"),
        related_name="uploads",
        on_delete=models.CASCADE,
    )
    kind = models.CharField(_("kind"), max_length=16, choices=UploadKind.choices)
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=UploadStatus.choices,
        default=UploadStatus.UNBOUND,
        db_index=True,
    )
    # Relative path inside UPLOAD_ROOT. Not exposed through any API.
    storage_key = models.CharField(_("storage key"), max_length=255, unique=True)
    mime = models.CharField(_("mime type"), max_length=64)
    bytes = models.PositiveIntegerField(_("byte size"))
    width = models.PositiveIntegerField(_("width"))
    height = models.PositiveIntegerField(_("height"))
    sha256 = models.CharField(_("sha256"), max_length=64, db_index=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True, db_index=True)
    bound_at = models.DateTimeField(_("bound at"), null=True, blank=True)
    orphaned_at = models.DateTimeField(_("orphaned at"), null=True, blank=True)

    class Meta:
        verbose_name = _("upload")
        verbose_name_plural = _("uploads")
        ordering = ["-created_at"]
        indexes = [
            # The cleanup sweep reads exactly this: old rows with no binding.
            models.Index(
                fields=["status", "created_at"],
                name="ix_uploads_status_created",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(bytes__gt=0),
                name="ck_uploads_bytes_positive",
            ),
            # A never-bound upload must not claim a binding time, and a bound
            # one must have one. ORPHAN is unconstrained: a row can be orphaned
            # either before it was ever bound or after it was released.
            models.CheckConstraint(
                condition=(
                    models.Q(status="ORPHAN")
                    | models.Q(status="BOUND", bound_at__isnull=False)
                    | models.Q(status="UNBOUND", bound_at__isnull=True)
                ),
                name="ck_uploads_bound_at_coherent",
            ),
            models.CheckConstraint(
                condition=models.Q(status="ORPHAN", orphaned_at__isnull=False)
                | ~models.Q(status="ORPHAN"),
                name="ck_uploads_orphaned_at_coherent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.id} ({self.status})"

    @property
    def extension(self) -> str:
        suffix = self.mime.partition("/")[2]
        return suffix.replace("jpeg", "jpg") or "bin"
