"""Pagination shared by the public API.

The contract fixes the list envelope as ``{count, next, previous, results}``,
which is exactly DRF's page-number pagination shape, so this only adds a
client-selectable page size with a hard ceiling. The ceiling matters: without
it ``?page_size=100000`` turns any list endpoint into an unbounded scan.
"""

from __future__ import annotations

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Page-number pagination with a bounded page size."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
