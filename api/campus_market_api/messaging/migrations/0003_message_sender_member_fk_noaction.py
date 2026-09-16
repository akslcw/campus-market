"""Switch the sender-is-member composite FK from RESTRICT to NO ACTION.

``0002`` created ``fk_messages_sender_is_member`` with ``ON DELETE RESTRICT``.
That is correct for a regular delete, but it is checked *immediately*: deleting
a conversation cascades both its membership rows and its messages, and a
RESTRICT constraint blocks the membership delete while the sender's messages
still exist. ``NO ACTION`` respects ``DEFERRABLE INITIALLY DEFERRED``, so the
pair is checked at commit - by which time the cascade has removed both sides
and the constraint passes.

The service layer still refuses non-member senders; this database constraint is
the backstop DOMAIN_DESIGN §4.4 requires, and it continues to fire on a member
row that outlives an individual message insert attempt (see test_db_constraint).
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0002_message_sender_member_fk"),
    ]

    operations = [
        migrations.RunSQL(
            sql=(
                "ALTER TABLE messaging_message "
                "DROP CONSTRAINT IF EXISTS fk_messages_sender_is_member"
            ),
            reverse_sql=(
                "ALTER TABLE messaging_message "
                "ADD CONSTRAINT fk_messages_sender_is_member "
                "FOREIGN KEY (conversation_id, sender_id) "
                "REFERENCES messaging_conversationmember (conversation_id, user_id) "
                "ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED"
            ),
        ),
        migrations.RunSQL(
            sql=(
                "ALTER TABLE messaging_message "
                "ADD CONSTRAINT fk_messages_sender_is_member "
                "FOREIGN KEY (conversation_id, sender_id) "
                "REFERENCES messaging_conversationmember (conversation_id, user_id) "
                "ON DELETE NO ACTION DEFERRABLE INITIALLY DEFERRED"
            ),
            reverse_sql=(
                "ALTER TABLE messaging_message "
                "DROP CONSTRAINT IF EXISTS fk_messages_sender_is_member"
            ),
        ),
    ]