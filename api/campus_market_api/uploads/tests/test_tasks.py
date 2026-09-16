"""The cleanup sweep.

The sweep deletes bytes, so most of what follows is about what it must *not*
touch. The two-phase design (mark, then delete a grace window later) is asserted
directly: with a real grace, one invocation marks and deletes nothing.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from campus_market_api.listings.tests.factories import make_image
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.tasks import cleanup_orphan_uploads
from campus_market_api.uploads.tests.factories import make_upload

pytestmark = pytest.mark.django_db

GRACE = 3600


def _age(upload: Upload, *, created: int, orphaned: int | None = None) -> Upload:
    """Backdate the timestamps the sweep filters on.

    ``created_at`` is ``auto_now_add`` and ``orphaned_at`` is written by the
    sweep, so neither can be set through the constructor.
    """
    now = timezone.now()
    Upload.objects.filter(pk=upload.pk).update(
        created_at=now - timedelta(seconds=created),
    )
    if orphaned is not None:
        Upload.objects.filter(pk=upload.pk).update(
            orphaned_at=now - timedelta(seconds=orphaned),
        )
    upload.refresh_from_db()
    return upload


def _stored_files() -> int:
    from pathlib import Path

    from campus_market_api.uploads.storage import get_private_storage

    return sum(
        1 for path in Path(get_private_storage().location).rglob("*") if path.is_file()
    )


class TestMarking:
    def test_a_fresh_unbound_upload_is_left_alone(self, verified_user):
        """A listing form that is still being filled in must keep its images."""
        upload = make_upload(verified_user)

        assert cleanup_orphan_uploads(grace_seconds=GRACE) == {"marked": 0, "purged": 0}

        upload.refresh_from_db()
        assert upload.status == UploadStatus.UNBOUND

    def test_an_old_unbound_upload_is_marked_but_not_deleted(self, verified_user):
        """One invocation marks; it does not also destroy.

        Being wrong once must cost a status flag, not somebody's photos.
        """
        upload = _age(make_upload(verified_user), created=GRACE * 2)

        result = cleanup_orphan_uploads(grace_seconds=GRACE)

        assert result == {"marked": 1, "purged": 0}
        upload.refresh_from_db()
        assert upload.status == UploadStatus.ORPHAN
        assert upload.orphaned_at is not None
        assert Upload.objects.filter(pk=upload.pk).exists()
        assert _stored_files() == 1

    def test_a_bound_upload_is_never_marked(self, verified_user):
        upload = make_upload(verified_user)
        make_image(make_listing(verified_user), upload)
        _age(upload, created=GRACE * 10)

        assert cleanup_orphan_uploads(grace_seconds=GRACE)["marked"] == 0

        upload.refresh_from_db()
        assert upload.status == UploadStatus.BOUND

    def test_an_old_upload_that_is_referenced_is_not_marked(self, verified_user):
        """The reference check runs under the row lock, and it is what matters.

        An upload referenced by a listing is in use no matter how old it is,
        and the age test alone would happily mark it.
        """
        upload = make_upload(verified_user)
        _age(upload, created=GRACE * 10)
        make_image(make_listing(verified_user), upload)

        assert cleanup_orphan_uploads(grace_seconds=GRACE)["marked"] == 0

        upload.refresh_from_db()
        assert upload.status != UploadStatus.ORPHAN

    def test_the_batch_size_bounds_one_sweep(self, verified_user):
        for _ in range(3):
            _age(make_upload(verified_user), created=GRACE * 2)

        assert cleanup_orphan_uploads(grace_seconds=GRACE, batch_size=2)["marked"] == 2
        assert Upload.objects.filter(status=UploadStatus.ORPHAN).count() == 2

    def test_uploads_of_every_kind_are_swept(self, verified_user):
        for kind in UploadKind.values:
            _age(make_upload(verified_user, kind=kind), created=GRACE * 2)

        assert cleanup_orphan_uploads(grace_seconds=GRACE)["marked"] == len(
            UploadKind.values,
        )


class TestPurging:
    def test_an_orphan_past_the_grace_loses_its_row_and_its_file(self, verified_user):
        upload = make_upload(verified_user)
        make_image(make_listing(verified_user), upload)  # creates the file, then:
        # Detach the reference, so the only thing keeping it is nothing.
        from campus_market_api.listings.models import ListingImage

        ListingImage.objects.all().delete()
        _age(upload, created=GRACE * 10, orphaned=GRACE * 2)
        Upload.objects.filter(pk=upload.pk).update(status=UploadStatus.ORPHAN)
        assert _stored_files() == 1

        result = cleanup_orphan_uploads(grace_seconds=GRACE)

        assert result == {"marked": 0, "purged": 1}
        assert not Upload.objects.filter(pk=upload.pk).exists()
        assert _stored_files() == 0

    def test_an_orphan_still_inside_the_grace_is_spared(self, verified_user):
        upload = _age(
            make_upload(verified_user),
            created=GRACE * 2,
            orphaned=10,
        )
        Upload.objects.filter(pk=upload.pk).update(status=UploadStatus.ORPHAN)

        assert cleanup_orphan_uploads(grace_seconds=GRACE)["purged"] == 0
        assert Upload.objects.filter(pk=upload.pk).exists()

    def test_an_orphan_that_gained_a_reference_is_spared(self, verified_user):
        """The case the two-phase split exists for.

        Between marking and purging, a client can complete the listing that
        uses the upload. The purge re-checks references rather than trusting
        the ORPHAN status, so the image survives - and the file with it.
        """
        listing = make_listing(verified_user)
        upload = _age(make_upload(verified_user), created=GRACE * 10)
        make_image(listing, upload)
        # Now reproduce the ordering the two-phase split exists for: the sweep
        # marked this upload ORPHAN while nothing referenced it, and the listing
        # that uses it committed afterwards. The status alone now says "delete
        # me", so a purge that trusted it would destroy a live listing's image.
        # (The reference is created first only because the sweep cannot actually
        # run midway through the test.)
        Upload.objects.filter(pk=upload.pk).update(
            status=UploadStatus.ORPHAN,
            orphaned_at=timezone.now() - timedelta(seconds=GRACE * 2),
        )

        result = cleanup_orphan_uploads(grace_seconds=GRACE)

        assert result == {"marked": 0, "purged": 0}
        upload.refresh_from_db()
        assert upload.status == UploadStatus.ORPHAN
        assert Upload.objects.filter(pk=upload.pk).exists()
        assert _stored_files() == 1

    def test_purging_bounds_itself_to_the_batch_size(self, verified_user):
        for _ in range(3):
            orphan = _age(
                make_upload(verified_user),
                created=GRACE * 10,
                orphaned=GRACE * 2,
            )
            Upload.objects.filter(pk=orphan.pk).update(status=UploadStatus.ORPHAN)

        assert cleanup_orphan_uploads(grace_seconds=GRACE, batch_size=2)["purged"] == 2
        assert Upload.objects.count() == 1


class TestTheTaskContract:
    def test_it_runs_through_celery_as_a_registered_task(self):
        """Guards the scheduling contract, not the function.

        The task is invoked by name from Celery beat, so a rename that left the
        function working would still stop the sweep from ever running.
        """
        from campus_market_api.uploads.tasks import cleanup_orphan_uploads as task

        assert task.name == "uploads.cleanup_orphan_uploads"

    def test_it_reports_both_counters_even_when_there_is_nothing_to_do(self):
        assert cleanup_orphan_uploads(grace_seconds=GRACE) == {
            "marked": 0,
            "purged": 0,
        }
