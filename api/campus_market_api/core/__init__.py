"""Cross-cutting helpers shared by every domain app.

``OutboxEvent`` (the realtime/notification outbox that S3-01 commits to) lives
here, alongside the small set of things the implemented apps genuinely share:
the DRF error envelope, pagination, the authoritative clock and row-lock
helpers, and the Unfold admin dashboard callbacks. The remaining DOMAIN_DESIGN
§2 core models (``IdempotencyKey``, ``AuditLog``, ``SiteConfig``) land with the
orders/ops batches that need them.
"""
