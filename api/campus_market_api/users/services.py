"""Small domain services that do not belong to a single view.

S3-01 needs exactly one of these for real: the block relation the messaging
domain checks before allowing a new message or a new conversation (DOMAIN_DESIGN
§15.1). ``block``/``unblock`` are the minimal writes; the calling *state* lives
in stage 4 (O02), so there is deliberately no HTTP endpoint here yet.
"""

from __future__ import annotations

from django.db.models import Q

from .models import UserBlock


def blocks_between(user_a, user_b) -> bool:
    """Whether either account has blocked the other.

    The block rule is symmetric in effect (it stops new communication in both
    directions) even though the stored rows are directional, so the messaging
    domain asks this one question and never exposes *which* side blocked.
    """
    if user_a.pk == user_b.pk:
        return False
    return UserBlock.objects.filter(
        Q(blocker=user_a, blocked=user_b) | Q(blocker=user_b, blocked=user_a),
    ).exists()


def block(blocker, blocked) -> UserBlock:
    """Create a block. Idempotent for a repeated (blocker, blocked) pair."""
    if blocker.pk == blocked.pk:
        raise ValueError("A user cannot block themselves.")
    row, _ = UserBlock.objects.get_or_create(blocker=blocker, blocked=blocked)
    return row


def unblock(blocker, blocked) -> bool:
    """Remove a block. Returns whether a row was deleted."""
    deleted, _ = UserBlock.objects.filter(blocker=blocker, blocked=blocked).delete()
    return bool(deleted)
