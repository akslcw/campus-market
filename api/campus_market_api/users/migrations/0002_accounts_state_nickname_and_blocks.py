"""Accounts: nickname, account state and user blocks.

``name`` is renamed rather than dropped and re-added so the change is a real
rename in the database too; the reverse operation is therefore lossless.
"""

import django.db.models.deletion
import django.db.models.functions.text
from django.conf import settings
from django.db import migrations
from django.db import models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameField(
            model_name="user",
            old_name="name",
            new_name="nickname",
        ),
        migrations.AlterField(
            model_name="user",
            name="nickname",
            field=models.CharField(
                blank=True,
                default="",
                max_length=32,
                verbose_name="nickname",
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="state",
            field=models.CharField(
                choices=[
                    ("ACTIVE", "Active"),
                    ("BANNED", "Banned"),
                    ("DEACTIVATED", "Deactivated"),
                ],
                db_index=True,
                default="ACTIVE",
                max_length=16,
                verbose_name="state",
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="state_changed_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="state changed at",
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="state_reason",
            field=models.TextField(blank=True, default="", verbose_name="state reason"),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("email"),
                name="uq_users_email_lower",
            ),
        ),
        migrations.CreateModel(
            name="UserBlock",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                (
                    "blocked",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="blocks_received",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="blocked",
                    ),
                ),
                (
                    "blocker",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="blocks_initiated",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="blocker",
                    ),
                ),
            ],
            options={
                "verbose_name": "user block",
                "verbose_name_plural": "user blocks",
            },
        ),
        migrations.AddConstraint(
            model_name="userblock",
            constraint=models.UniqueConstraint(
                fields=("blocker", "blocked"),
                name="uq_user_blocks_pair",
            ),
        ),
        migrations.AddConstraint(
            model_name="userblock",
            constraint=models.CheckConstraint(
                condition=models.Q(("blocker", models.F("blocked")), _negated=True),
                name="ck_user_blocks_not_self",
            ),
        ),
    ]
