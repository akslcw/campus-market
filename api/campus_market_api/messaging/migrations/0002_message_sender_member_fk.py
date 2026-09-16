"""Enforce at the database that a message's sender is a member of its conversation.

Django cannot express a composite foreign key, so this is added directly. The
referenced columns are the unique pair ``(conversation_id, user_id)`` of
``conversation_members``, and the referencing pair is ``(conversation_id,
sender_id)`` of ``message``.

``DEFERRABLE INITIALLY DEFERRED`` lets the transaction surface a violation at
commit rather than when a single row is changed, which keeps conversation
deletion cascades (members and messages both cascade from the conversation)
from tripping the constraint mid-delete.
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=(
                "ALTER TABLE messaging_message "
                "ADD CONSTRAINT fk_messages_sender_is_member "
                "FOREIGN KEY (conversation_id, sender_id) "
                "REFERENCES messaging_conversationmember (conversation_id, user_id) "
                "ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED"
            ),
            reverse_sql=(
                "ALTER TABLE messaging_message "
                "DROP CONSTRAINT IF EXISTS fk_messages_sender_is_member"
            ),
        ),
    ]