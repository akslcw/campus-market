"""Register the outbox sweep as a django-celery-beat periodic task.

The project's beat scheduler is the DatabaseScheduler (see base.py), so a static
``CELERY_BEAT_SCHEDULE`` entry would be silently ignored. The sweep therefore
lives in the scheduler's own tables, as an interval of 10 seconds on
``core.publish_outbox``. The task itself is idempotent - it only dispatches rows
with ``published_at IS NULL`` - so running it every 10 seconds is cheap and safe.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    IntervalSchedule = apps.get_model("django_celery_beat", "IntervalSchedule")
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")

    interval, _ = IntervalSchedule.objects.get_or_create(
        every=10,
        period="seconds",
    )
    PeriodicTask.objects.get_or_create(
        name="publish-outbox-sweep",
        defaults={
            "task": "core.publish_outbox",
            "interval": interval,
            "enabled": True,
        },
    )


def backwards(apps, schema_editor):
    PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
    PeriodicTask.objects.filter(name="publish-outbox-sweep").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_outboxevent_last_attempt_at_and_more"),
        ("django_celery_beat", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]