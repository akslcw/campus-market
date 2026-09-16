"""Row-locking helpers implementing the project's fixed lock order.

DOMAIN_DESIGN.md INV-6 fixes the order in which rows may be locked:

    user rows (id ASC) -> listing -> order -> conversation -> upload (id ASC)

Every write path takes its locks in that order. Taking them in a different
order in one code path is how deadlocks are created, so the helpers here are
the only sanctioned way to lock a user row or an upload row.

``FOR SHARE`` is used for user rows rather than ``FOR UPDATE`` on purpose. A
participant's row is locked to stop an account-state change (ban, deactivation)
from committing while a domain action is in flight, and read-share locks do not
serialise harmless concurrent actions between two different buyers. Django's
``select_for_update()`` can only emit ``FOR UPDATE``, so these two helpers drop
to raw SQL.
"""

from __future__ import annotations

from django.db import connection

from campus_market_api.users.models import User


def _quote(table: str) -> str:
    return connection.ops.quote_name(table)


def lock_user_row_for_share(user_id: int) -> None:
    """Take ``FOR SHARE`` on one user row.

    Raises ``User.DoesNotExist`` if the row is gone. Callers must re-read the
    account state *after* this returns: the row may have changed between the
    authentication lookup and the lock (DOMAIN_DESIGN.md section 8.3).
    """
    # ``_meta.db_table`` is Django's documented way to read a model's table
    # name, and it is the only way to build this statement without hard-coding
    # the name a second time.
    table = _quote(User._meta.db_table)  # noqa: SLF001
    with connection.cursor() as cursor:
        # S608: the table name is model metadata, not input, and is quoted.
        cursor.execute(f"SELECT id FROM {table} WHERE id = %s FOR SHARE", [user_id])  # noqa: S608
        if cursor.fetchone() is None:
            raise User.DoesNotExist


def lock_user_rows_for_share(user_ids) -> None:
    """Take ``FOR SHARE`` on several user rows, ascending by id as INV-6 requires.

    ``None`` entries are skipped: callers often pass "the seller of this
    listing, if it still exists" and a missing listing must not turn into a
    sorting error before the caller gets to report the real problem.
    """
    for user_id in sorted({user_id for user_id in user_ids if user_id is not None}):
        lock_user_row_for_share(user_id)
