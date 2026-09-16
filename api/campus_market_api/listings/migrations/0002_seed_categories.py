"""Seed the initial category list.

Idempotent (``get_or_create`` on the unique name), so re-running the migration
on a database that already has these rows is a no-op rather than a duplicate
key error.

Categories are seeded rather than hard-coded in the application because
operators can rename, reorder and deactivate them from the admin; the code must
not hold a second opinion about what the list is.
"""

from __future__ import annotations

from django.db import migrations

CATEGORIES = [
    ("教材书籍", 10),
    ("电子数码", 20),
    ("生活用品", 30),
    ("服饰鞋包", 40),
    ("运动户外", 50),
    ("美妆个护", 60),
    ("零食食品", 70),
    ("票券卡类", 80),
    ("其他", 99),
]


def seed(apps, schema_editor):
    Category = apps.get_model("listings", "Category")
    for name, sort_order in CATEGORIES:
        Category.objects.get_or_create(
            name=name,
            defaults={"sort_order": sort_order, "is_active": True},
        )


def unseed(apps, schema_editor):
    Category = apps.get_model("listings", "Category")
    # Only rows this migration created and nothing has since used: a category
    # referenced by a listing is protected by the FK and reversing would fail,
    # which is the correct outcome rather than a reverse that silently deletes
    # listings' category.
    Category.objects.filter(
        name__in=[name for name, _ in CATEGORIES],
        listings__isnull=True,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("listings", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
