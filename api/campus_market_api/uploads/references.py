"""Who is holding an upload?

DOMAIN_DESIGN.md section 12.1 lists the references that protect an upload from
cleanup: ``ListingImage.upload``, ``Message.attachment``, ``Order.cover_upload``
and ``ReportEvidence.upload``. Two of those models do not exist in this batch.

Rather than hard-coding today's two and quietly forgetting the other two later,
the reference relations are discovered from the app registry: any concrete
model with a foreign key to ``Upload`` counts. When the messaging/orders/ops
apps land, their references protect uploads automatically, with no change here.

There is still a database-level backstop: those foreign keys are declared with
``on_delete=RESTRICT``, so a cleanup that somehow decided an upload was unused
would be refused by PostgreSQL rather than silently destroying evidence.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.apps import apps as django_apps
from django.db import models

if TYPE_CHECKING:
    # The two lookups below are annotated with the iterable they accept and
    # never build one themselves.
    from collections.abc import Iterable


def upload_reference_fields() -> list[tuple[type[models.Model], str]]:
    """Every (model, field name) pair that points at ``Upload``."""
    # Local so that this module stays importable from ``models`` itself; the
    # registry walk below needs every model registered anyway.
    from .models import Upload  # noqa: PLC0415

    found: list[tuple[type[models.Model], str]] = []
    for model in django_apps.get_models():
        if model is Upload:
            continue
        # Django's documented introspection API; the models walked here are
        # discovered at runtime and none of them is defined in this module.
        for field in model._meta.get_fields():  # noqa: SLF001
            if not isinstance(field, (models.ForeignKey, models.OneToOneField)):
                continue
            if field.related_model is Upload:
                found.append((model, field.name))
    return found


def referenced_upload_ids(upload_ids: Iterable) -> set:
    """Subset of ``upload_ids`` that at least one model still references.

    One query per referencing model regardless of how many ids are passed, so
    the cleanup sweep stays a handful of queries instead of one per row.
    """
    candidates = list(upload_ids)
    if not candidates:
        return set()
    referenced: set = set()
    for model, field_name in upload_reference_fields():
        lookup = f"{field_name}__in"
        referenced.update(
            # ``_default_manager``: discovered models may rename ``objects``.
            model._default_manager.filter(**{lookup: candidates})  # noqa: SLF001
            .values_list(f"{field_name}_id", flat=True)
            .distinct(),
        )
    return referenced


def count_upload_references(upload_id) -> int:
    """Number of rows pointing at one upload."""
    return len(referenced_upload_ids([upload_id]))
