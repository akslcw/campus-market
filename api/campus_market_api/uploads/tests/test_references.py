"""Who is holding an upload, and what that protects.

The reference relations are discovered from the app registry rather than
hard-coded, so the tests below check both halves of that promise: today's
relation (``ListingImage.upload``) is found, and the discovery keeps working for
relations that do not exist yet.
"""

from __future__ import annotations

import pytest
from django.db import models

from campus_market_api.listings.tests.factories import make_image
from campus_market_api.listings.tests.factories import make_listing
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.references import count_upload_references
from campus_market_api.uploads.references import referenced_upload_ids
from campus_market_api.uploads.references import upload_reference_fields
from campus_market_api.uploads.services import release_upload
from campus_market_api.uploads.tests.factories import make_upload

pytestmark = pytest.mark.django_db


class TestDiscovery:
    def test_the_listing_image_relation_is_found(self):
        found = {(model.__name__, field) for model, field in upload_reference_fields()}
        assert ("ListingImage", "upload") in found

    def test_every_foreign_key_to_upload_is_discovered(self):
        """Compared against an independent walk of the app registry.

        The design names four models that will reference an upload and only two
        exist so far. The regression this guards is someone replacing the
        registry walk with a literal list: the literal list would pass today and
        silently omit whatever referencing model lands next, at which point the
        sweep would delete an upload an order or a report still pointed at.
        """
        from django.apps import apps as django_apps

        # The expected set is rebuilt by hand here, from Django's own model
        # introspection, so that agreeing with ``upload_reference_fields`` is
        # evidence and not a tautology.
        expected = set()
        for model in django_apps.get_models():
            for field in model._meta.get_fields():  # noqa: SLF001
                if not isinstance(field, models.ForeignKey):
                    continue
                if field.related_model is Upload:
                    expected.add((model._meta.label, field.name))  # noqa: SLF001

        found = {
            (model._meta.label, field)  # noqa: SLF001
            for model, field in upload_reference_fields()
        }
        assert found == expected
        # And not vacuously: the relation that exists today is in there.
        assert found

    def test_an_unreferenced_upload_counts_zero(self, verified_user):
        upload = make_upload(verified_user)
        assert count_upload_references(upload.pk) == 0
        assert referenced_upload_ids([upload.pk]) == set()

    def test_a_referenced_upload_is_reported(self, verified_user):
        upload = make_upload(verified_user)
        listing = make_listing(verified_user)
        make_image(listing, upload)

        assert count_upload_references(upload.pk) == 1
        assert referenced_upload_ids([upload.pk]) == {upload.pk}

    def test_both_uploads_are_classified_in_one_pass(self, verified_user):
        used = make_upload(verified_user)
        unused = make_upload(verified_user)
        make_image(make_listing(verified_user), used)

        # The caller passes a batch and gets back only the referenced subset,
        # so the caller never has to map results back itself.
        assert referenced_upload_ids([used.pk, unused.pk]) == {used.pk}


class TestRelease:
    def test_an_unreferenced_upload_becomes_orphaned(self, verified_user):
        upload = make_upload(verified_user)
        release_upload(upload)

        upload.refresh_from_db()
        assert upload.status == UploadStatus.ORPHAN
        assert upload.orphaned_at is not None

    def test_a_referenced_upload_is_not_orphaned(self, verified_user):
        """The guard that keeps a live listing's image from being swept.

        The caller may have decided to release the upload before a binding
        transaction committed, so the reference is re-checked here rather than
        trusted from the caller.
        """
        upload = make_upload(verified_user)
        make_image(make_listing(verified_user), upload)

        release_upload(upload)

        upload.refresh_from_db()
        assert upload.status == UploadStatus.BOUND
        assert upload.orphaned_at is None


class TestTheDatabaseBackstop:
    def test_deleting_a_referenced_upload_is_refused_by_the_database(
        self,
        verified_user,
    ):
        """``on_delete=RESTRICT`` is the guarantee of last resort.

        The sweep checks first, but a bug there must not be able to destroy
        bytes something still points at - PostgreSQL refuses the delete.
        """
        from django.db.models import RestrictedError

        upload = make_upload(verified_user)
        make_image(make_listing(verified_user), upload)

        with pytest.raises(RestrictedError):
            upload.delete()

        assert Upload.objects.filter(pk=upload.pk).exists()

    def test_the_reference_column_is_declared_restrict(self):
        """Reads the declaration, so weakening it fails here, not in production."""
        from campus_market_api.listings.models import ListingImage

        field = ListingImage._meta.get_field("upload")  # noqa: SLF001
        assert isinstance(field, models.ForeignKey)
        assert field.remote_field.on_delete is models.RESTRICT
