"""Celery tasks for the outbox.

The sweep task is what makes delivery durable: the post-commit ``wake`` may be
lost, but ``publish_outbox`` runs on a beat schedule (see CELERY_BEAT_SCHEDULE
in base.py) and re-delivers anything still unpublished. It is idempotent by
construction - it only touches rows with ``published_at IS NULL``.
"""

from celery import shared_task

from campus_market_api.core import outbox


@shared_task(name="core.publish_outbox")
def publish_outbox() -> int:
    return outbox.dispatch_due()
