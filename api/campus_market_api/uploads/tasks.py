"""Background cleanup of uploads nothing points at.

An upload is created *before* the row that will reference it: the client
uploads a file, gets an id back, and only later submits the listing that uses
it. Between those two moments the upload has no reference, and a client that
never finishes the listing leaves it behind forever. This task is the sweep
that reclaims those bytes.

The safety property that makes the sweep possible is a lock ordering rule that
the binding side must obey: **any transaction that writes a reference to an
upload takes a row lock on that upload first** (``select_for_update``, taken
inside the same transaction that inserts the reference). With that rule, the
sweep can hold the row lock while it decides, and a binding that commits
concurrently either happens entirely before the sweep looked (in which case the
reference is visible and the upload is skipped) or entirely after (in which
case the binding waits for the sweep and finds the row ORPHAN, which the
binding code must reject).

Marking and deleting are split into two passes so that being wrong once is not
destructive: the first pass only flips a status, and the second pass - a grace
window later - is the only thing that removes bytes.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Upload
from .models import UploadStatus
from .references import referenced_upload_ids
from .services import delete_upload_file

logger = logging.getLogger(__name__)

# How long an unreferenced upload is left alone. Long enough that a slow
# listing form submission still finds its images; short enough that abandoned
# uploads do not accumulate.
DEFAULT_GRACE_SECONDS = 24 * 60 * 60

# Batch size, so one sweep cannot lock an unbounded number of rows at once.
DEFAULT_BATCH_SIZE = 200


@shared_task(name="uploads.cleanup_orphan_uploads")
def cleanup_orphan_uploads(
    grace_seconds: int | None = None,
    batch_size: int | None = None,
) -> dict[str, int]:
    """Reclaim uploads with no reference. Returns per-phase counters."""
    grace = (
        grace_seconds
        if grace_seconds is not None
        else getattr(
            settings,
            "UPLOAD_CLEANUP_GRACE_SECONDS",
            DEFAULT_GRACE_SECONDS,
        )
    )
    limit = (
        batch_size
        if batch_size is not None
        else getattr(settings, "UPLOAD_CLEANUP_BATCH_SIZE", DEFAULT_BATCH_SIZE)
    )
    now = timezone.now()

    marked = _mark_abandoned(now - timedelta(seconds=grace), limit)
    deleted = _purge_orphans(now - timedelta(seconds=grace), limit)

    if marked or deleted:
        logger.info(
            "upload cleanup: marked=%d purged=%d",
            marked,
            deleted,
        )
    return {"marked": marked, "purged": deleted}


def _mark_abandoned(cutoff, limit: int) -> int:
    """UNBOUND uploads older than the cutoff with nothing pointing at them."""
    marked = 0
    with transaction.atomic():
        candidates = list(
            Upload.objects.select_for_update(skip_locked=True)
            .filter(status=UploadStatus.UNBOUND, created_at__lt=cutoff)
            .order_by("created_at")
            .values_list("pk", flat=True)[:limit],
        )
        if not candidates:
            return 0

        # Re-check under the lock. A reference inserted while we were selecting
        # is committed by now or is waiting on the very rows we hold.
        still_referenced = referenced_upload_ids(candidates)
        abandoned = [pk for pk in candidates if pk not in still_referenced]
        if abandoned:
            marked = Upload.objects.filter(pk__in=abandoned).update(
                status=UploadStatus.ORPHAN,
                orphaned_at=timezone.now(),
            )
    return marked


def _purge_orphans(cutoff, limit: int) -> int:
    """Delete the bytes and rows of uploads orphaned before the cutoff."""
    purged = 0
    with transaction.atomic():
        candidates = list(
            Upload.objects.select_for_update(skip_locked=True)
            .filter(status=UploadStatus.ORPHAN, orphaned_at__lt=cutoff)
            .order_by("orphaned_at")
            .values_list("pk", flat=True)[:limit],
        )
        if not candidates:
            return 0

        # Belt and braces: the database enforces the same thing through
        # ON DELETE RESTRICT on every referencing column, but checking first
        # keeps a stale row from aborting the whole batch.
        still_referenced = referenced_upload_ids(candidates)
        removable = [pk for pk in candidates if pk not in still_referenced]

        for upload in Upload.objects.filter(pk__in=removable):
            # File first: a stray file with no row is invisible and cheap to
            # clean up later, a row with no file is a broken read.
            delete_upload_file(upload)
            upload.delete()
            purged += 1
    return purged
