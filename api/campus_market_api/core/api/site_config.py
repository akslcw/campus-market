"""What ``GET /api/v1/config/`` publishes, and where each value comes from.

The payload is built here rather than in the serializer because the decision
worth reviewing is not how the fields are rendered - they are plain strings -
but *which* values may leave the server at all. One function, one allowlist,
so that adding a setting to the deployment cannot accidentally add it to the
public API.

Three rules the field list is kept to:

* **Deployment facts only.** Site name, campus name, contact channel and the
  three pieces of operator-written prose. Nothing about the running process,
  the version, the database, or which features are enabled internally.
* **Empty means unconfigured, and that is reported honestly.** The project
  ships no terms, no privacy notice and no contact address of its own. A
  default invented here would be a fabricated campus policy or a fabricated
  way to reach a human, so the value stays empty and the client shows its own
  clearly-labelled fallback (requirement CONFIG-01, 不虚构校园条款).
* **One number, from the domain, not from settings.** The listing form has to
  know the per-listing image limit before it uploads anything; the limit is
  fixed by ``listings.models.MAX_LISTING_IMAGES`` (a database constraint is
  derived from it), so the endpoint publishes that constant rather than
  introducing a second, editable copy of the same rule.

The text fields are plain text. They are not sanitised here because they are
not HTML: the client renders them escaped. An operator who wants a link in the
terms writes the URL, and it stays text.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings


def site_config() -> dict[str, Any]:
    """The complete public configuration payload.

    Read at request time rather than at import time: ``override_settings`` in a
    test, and a settings module that computes a value, both have to be visible
    here.
    """
    from campus_market_api.listings.models import MAX_LISTING_IMAGES  # noqa: PLC0415

    return {
        "site_name": settings.SITE_NAME,
        "campus_name": settings.CAMPUS_NAME,
        "contact": settings.SITE_CONTACT,
        "terms": settings.SITE_TERMS,
        "privacy": settings.SITE_PRIVACY,
        "trade_rules": settings.SITE_TRADE_RULES,
        "max_images_per_listing": MAX_LISTING_IMAGES,
    }
