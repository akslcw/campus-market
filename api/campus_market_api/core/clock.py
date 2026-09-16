"""The authoritative clock.

INV-5: once a transaction has taken its locks, "now" is read from the database
with ``clock_timestamp()`` - not from the application process. Two application
servers have two clocks, and a moment decided from the wrong one can order two
transactions backwards; ``clock_timestamp()`` is also unaffected by the
transaction's start time (``now()``/``CURRENT_TIMESTAMP`` is the transaction
start, which is exactly the wrong value after a lock has been waited on).
"""

from __future__ import annotations

from django.db import connection


def db_now():
    """Current timestamp as PostgreSQL sees it."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT clock_timestamp()")
        return cursor.fetchone()[0]
