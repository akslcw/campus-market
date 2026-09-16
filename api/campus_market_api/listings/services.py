"""Every write to a listing goes through here.

The rule this module exists to enforce is that ``moderation_status`` and
``sale_status`` are never written by a serializer. A serializer validates
input; it does not know whether a seller is allowed to take a listing off the
shelf right now, and it cannot see the locks. So the API layer passes validated
data in, and this layer decides.

Locks follow INV-6: participant user rows (id ascending, ``FOR SHARE``)
-> listing -> ... -> upload. The user lock is what makes "is the seller
banned?" a stable answer for the rest of the transaction; without it a ban
committed mid-transaction would be missed and a banned seller's action would
land.
"""

from __future__ import annotations

import uuid

from django.db import transaction

from campus_market_api.core.clock import db_now
from campus_market_api.core.locking import lock_user_rows_for_share
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.models import UploadKind
from campus_market_api.uploads.models import UploadStatus
from campus_market_api.uploads.services import release_upload

from .models import MAX_LISTING_IMAGES
from .models import Category
from .models import Favorite
from .models import Listing
from .models import ListingImage
from .models import ModerationStatus
from .models import SaleStatus
from .slots import slot_held_by_other
from .visibility import publicly_visible_q


class ListingActionDenied(Exception):  # noqa: N818 - the domain's word, not an error
    """A domain rule refused this action.

    ``code`` is a stable machine-readable reason, ``detail`` is a message
    written for the person who hit it (they are usually the seller themselves,
    not an attacker, so the messages are specific rather than vague).
    """

    code = "listing_action_denied"
    detail = "This action is not allowed."

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.detail)
        if detail:
            self.detail = detail


class NotListingOwner(ListingActionDenied):
    code = "listing_not_owned"
    detail = "This listing belongs to someone else."


class InvalidListingTransition(ListingActionDenied):
    code = "invalid_transition"
    detail = "This action is not available for the listing's current state."


class ListingSlotHeld(ListingActionDenied):
    code = "listing_slot_held"
    detail = "An order is holding this listing; resolve that order before changing it."


class ReviewConflict(ListingActionDenied):
    code = "review_conflict"
    detail = (
        "The listing was withdrawn or edited after you opened it. "
        "Reload and review the current version."
    )


class ListingIncomplete(ListingActionDenied):
    code = "listing_incomplete"
    detail = "The listing is missing required content."


class ImageBindingRejected(ListingActionDenied):
    code = "invalid_image"
    detail = "One of the images cannot be used for this listing."


class TooManyImages(ListingActionDenied):
    code = "too_many_images"
    detail = f"A listing can have at most {MAX_LISTING_IMAGES} images."


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _lock_listing(listing_id) -> Listing:
    """Lock and return one listing, or raise if it is gone."""
    try:
        return Listing.objects.select_for_update().get(pk=listing_id)
    except (Listing.DoesNotExist, ValueError, TypeError) as exc:
        raise InvalidListingTransition("This listing no longer exists.") from exc


def _assert_no_slot_holder(listing: Listing) -> None:
    """R3: a listing with a slot holder may not be edited or taken off shelf."""
    if slot_held_by_other(listing.pk):
        raise ListingSlotHeld


def _assert_sellable_content(listing: Listing) -> None:
    if not listing.title.strip():
        raise ListingIncomplete("A title is required.")
    if not listing.description.strip():
        raise ListingIncomplete("A description is required.")
    if listing.price_cents < 0:
        raise ListingIncomplete("A price is required.")


def _require_owner(listing: Listing, actor) -> None:
    if listing.seller_id != actor.pk:
        raise NotListingOwner


# --------------------------------------------------------------------------- #
# image binding
# --------------------------------------------------------------------------- #


def _require_bindable(upload: Upload, actor, existing: dict) -> None:
    """Refuse an upload this actor may not put on this listing.

    Split out of ``bind_images`` so the loop there reads as the two things it
    does - check everything, then write - instead of as one long branch.

    The four refusals are kept together and in this order on purpose. Ownership
    comes first because "that image is not yours" is the answer that must not
    leak whether somebody else's upload exists; the rest describe the upload's
    own state, which the owner is entitled to see. Each is a distinct
    client-visible ``detail``, so they cannot be collapsed into one check.

    ``existing`` is the listing's current images keyed by upload id: an upload
    already ``BOUND`` is acceptable exactly when it is bound *here*, which is
    what lets a client resend a payload it already sent.
    """
    if upload.owner_id != actor.pk:
        raise ImageBindingRejected("An image belongs to another account.")
    if upload.kind != UploadKind.LISTING:
        raise ImageBindingRejected("An image was not uploaded for a listing.")
    if upload.status == UploadStatus.ORPHAN:
        raise ImageBindingRejected("An image is no longer available.")
    if upload.status == UploadStatus.BOUND and upload.pk not in existing:
        raise ImageBindingRejected("An image is already used elsewhere.")


def bind_images(listing: Listing, actor, upload_ids: list) -> None:
    """Make the listing's images exactly ``upload_ids``, in order.

    Called with the listing row already locked, inside the caller's
    transaction. Two rules are enforced here that no serializer can enforce:

    * The upload must belong to the actor. An id guessed from someone else's
      upload would otherwise let a seller publish another person's image.
    * The upload must not already be bound to a different resource. Rebinding
      to the *same* listing is allowed so a client can retry a save.

    Upload rows are locked (``select_for_update``) before the reference is
    written. That lock is half of the contract with the upload cleanup sweep
    (see ``uploads/tasks.py``): the sweep holds the same lock before deciding
    an upload is unreferenced, so a binding that races the sweep is
    serialised rather than lost.
    """
    if len(upload_ids) > MAX_LISTING_IMAGES:
        raise TooManyImages

    # Ordered, de-duplicated. A repeated id in the payload is a client bug;
    # treating it as one image is friendlier than failing the whole save, but
    # silently accepting it would produce two positions for one upload and hit
    # the unique constraint, so it is collapsed here.
    ordered: list[uuid.UUID] = []
    for raw in upload_ids:
        try:
            value = raw if isinstance(raw, uuid.UUID) else uuid.UUID(str(raw))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ImageBindingRejected("An image id is not a valid id.") from exc
        if value not in ordered:
            ordered.append(value)

    locked = {
        upload.pk: upload
        for upload in Upload.objects.select_for_update().filter(pk__in=ordered)
    }
    if len(locked) != len(ordered):
        raise ImageBindingRejected("An image does not exist.")

    existing = {
        image.upload_id: image
        for image in ListingImage.objects.select_for_update().filter(listing=listing)
    }

    # Every refusal happens before anything is written, so a payload that names
    # one bad image leaves the listing's images exactly as they were.
    for upload_id in ordered:
        _require_bindable(locked[upload_id], actor, existing)

    # Release images that are no longer part of the payload, then rewrite the
    # survivors. Positions are assigned from the payload order.
    keep = set(ordered)
    removed = [image for upload_id, image in existing.items() if upload_id not in keep]
    for image in removed:
        image.delete()
        # The upload row is already locked above, so this reference count is
        # stable for the rest of the transaction.
        release_upload(locked.get(image.upload_id) or image.upload)

    now_ts = db_now()
    # Positions are unique per listing, so a reordering is a permutation and
    # cannot be written one row at a time: moving a row onto the position a
    # survivor still occupies violates ``uq_listing_images_listing_position``
    # before the survivor has had a chance to move. Rows already in their final
    # position are left alone; the ones that move are cleared in a single
    # statement first, which frees exactly the positions they are about to take.
    final_position = {upload_id: position for position, upload_id in enumerate(ordered)}
    moving = [
        image
        for upload_id, image in existing.items()
        if upload_id in keep and image.position != final_position[upload_id]
    ]
    if moving:
        ListingImage.objects.filter(pk__in=[image.pk for image in moving]).delete()
    moving_upload_ids = {image.upload_id for image in moving}

    ListingImage.objects.bulk_create(
        ListingImage(
            listing=listing,
            upload=locked[upload_id],
            position=final_position[upload_id],
        )
        for upload_id in ordered
        if upload_id not in existing or upload_id in moving_upload_ids
    )

    Upload.objects.filter(pk__in=ordered).update(
        status=UploadStatus.BOUND,
        bound_at=now_ts,
    )


def apply_content(listing: Listing, data: dict) -> None:
    """Write validated content fields onto ``listing`` (not saved here)."""
    for field in ("title", "description", "price_cents", "condition"):
        if field in data:
            setattr(listing, field, data[field])
    if "category" in data:
        category = data["category"]
        if not isinstance(category, Category):
            raise ListingIncomplete("Unknown category.")
        if not category.is_active:
            raise ListingIncomplete("That category is not available.")
        listing.category = category


# --------------------------------------------------------------------------- #
# seller actions
# --------------------------------------------------------------------------- #


@transaction.atomic
def create_listing(*, seller, data: dict, upload_ids: list) -> Listing:
    """Create a DRAFT. Nothing is public until an operator approves it."""
    lock_user_rows_for_share([seller.pk])
    listing = Listing(seller=seller)
    apply_content(listing, data)
    listing.moderation_status = ModerationStatus.DRAFT
    # Explicit even though the model default is OFF_SHELF: this is the
    # invariant, and it should be visible at the point it is established.
    listing.sale_status = SaleStatus.OFF_SHELF
    listing.save()
    bind_images(listing, seller, upload_ids)
    return listing


@transaction.atomic
def update_listing(
    *,
    listing_id,
    actor,
    data: dict,
    upload_ids: list | None,
) -> Listing:
    """Edit a listing the actor owns.

    Three states refuse the edit outright, each for a different reason:

    * ``PENDING`` - the operator is reading a specific version; editing now
      would mean the version they approve is not the version that goes live
      (LIST-7). The seller withdraws first.
    * ``SOLD`` - a completed sale is not editable (LIST-3).
    * a held slot - the listing's exclusive slot is already promised to an
      order (R3/LIST-2).

    An ``APPROVED`` edit is allowed but demotes the listing to ``PENDING`` and
    takes it off the shelf: changing approved content invalidates the approval
    (契约: "approved edit removes public visibility and becomes PENDING").
    """
    lock_user_rows_for_share([actor.pk, listing_id_seller_hint(listing_id)])
    listing = _lock_listing(listing_id)
    _require_owner(listing, actor)
    _assert_no_slot_holder(listing)

    if listing.sale_status == SaleStatus.SOLD:
        raise InvalidListingTransition("A sold listing cannot be edited.")
    if listing.moderation_status == ModerationStatus.PENDING:
        raise InvalidListingTransition(
            "Withdraw the submission before editing.",
        )

    was_approved = listing.moderation_status == ModerationStatus.APPROVED
    apply_content(listing, data)
    listing.content_version += 1
    if was_approved:
        listing.moderation_status = ModerationStatus.PENDING
        listing.sale_status = SaleStatus.OFF_SHELF
        listing.reviewed_by = None
        listing.reviewed_at = None
    listing.save()

    if upload_ids is not None:
        bind_images(listing, actor, upload_ids)
    return listing


def listing_id_seller_hint(listing_id) -> int | None:
    """Seller id for lock ordering, or ``None`` if the listing is gone.

    The lock order requires the seller's user row to be locked before the
    listing row, which means knowing the seller before locking the listing.
    Reading it unlocked is safe: if the seller changes, the subsequent
    ``_lock_listing`` + ownership check refuses the action anyway.
    """
    return (
        Listing.objects.filter(pk=listing_id)
        .values_list("seller_id", flat=True)
        .first()
    )


@transaction.atomic
def submit_listing(*, listing_id, actor) -> Listing:
    """DRAFT/REJECTED -> PENDING. Never touches the sale axis."""
    lock_user_rows_for_share(
        [actor.pk, listing_id_seller_hint(listing_id)],
    )
    listing = _lock_listing(listing_id)
    _require_owner(listing, actor)

    if listing.moderation_status not in (
        ModerationStatus.DRAFT,
        ModerationStatus.REJECTED,
    ):
        raise InvalidListingTransition("This listing is not awaiting submission.")
    if listing.sale_status == SaleStatus.SOLD:
        raise InvalidListingTransition("A sold listing cannot be resubmitted.")
    _assert_sellable_content(listing)
    if not ListingImage.objects.filter(listing=listing).exists():
        raise ListingIncomplete("At least one image is required.")

    listing.moderation_status = ModerationStatus.PENDING
    # The seller has had their chance to fix things; the previous rejection
    # note is no longer the current answer, but it stays in the row history
    # until an operator writes a new one.
    listing.reviewed_by = None
    listing.reviewed_at = None
    listing.save(
        update_fields=[
            "moderation_status",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ],
    )
    return listing


@transaction.atomic
def withdraw_submission(*, listing_id, actor) -> Listing:
    """PENDING -> DRAFT.

    This is the reason the review guards exist: an operator may be looking at
    the PENDING row right now, and their approval must not land after the
    seller has taken the listing back (LIST-7).
    """
    lock_user_rows_for_share(
        [actor.pk, listing_id_seller_hint(listing_id)],
    )
    listing = _lock_listing(listing_id)
    _require_owner(listing, actor)
    if listing.moderation_status != ModerationStatus.PENDING:
        raise InvalidListingTransition("This listing is not pending review.")

    listing.moderation_status = ModerationStatus.DRAFT
    listing.save(update_fields=["moderation_status", "updated_at"])
    return listing


@transaction.atomic
def take_off_shelf(*, listing_id, actor) -> Listing:
    """ON_SALE -> OFF_SHELF, seller-initiated.

    Only ``ON_SALE`` has this transition. ``SOLD`` therefore has no path out
    of the sale terminal state, and ``RESERVED`` is refused because a slot
    holder's promise must be resolved first (R3).
    """
    lock_user_rows_for_share(
        [actor.pk, listing_id_seller_hint(listing_id)],
    )
    listing = _lock_listing(listing_id)
    _require_owner(listing, actor)
    _assert_no_slot_holder(listing)
    if listing.sale_status != SaleStatus.ON_SALE:
        raise InvalidListingTransition(
            "Only a listing that is on sale can be taken off the shelf.",
        )

    listing.sale_status = SaleStatus.OFF_SHELF
    listing.save(update_fields=["sale_status", "updated_at"])
    return listing


@transaction.atomic
def delete_draft(*, listing_id, actor) -> None:
    """Remove a DRAFT the seller never submitted, releasing its images."""
    lock_user_rows_for_share(
        [actor.pk, listing_id_seller_hint(listing_id)],
    )
    listing = _lock_listing(listing_id)
    _require_owner(listing, actor)
    if listing.moderation_status != ModerationStatus.DRAFT:
        raise InvalidListingTransition("Only a draft can be deleted.")
    _assert_no_slot_holder(listing)

    images = list(
        ListingImage.objects.select_for_update().filter(listing=listing),
    )
    upload_ids = [image.upload_id for image in images]
    ListingImage.objects.filter(listing=listing).delete()
    # Released after the references are gone, so each upload is actually
    # eligible (``release_upload`` re-checks the reference count).
    for upload in Upload.objects.select_for_update().filter(pk__in=upload_ids):
        release_upload(upload)
    listing.delete()


# --------------------------------------------------------------------------- #
# operator actions
# --------------------------------------------------------------------------- #


@transaction.atomic
def approve_listing(*, listing_id, ops, reviewed_version: int) -> Listing:
    """PENDING -> APPROVED, with R1 applied.

    The decision is written as a guarded ``UPDATE`` rather than a load-modify-
    save: ``moderation_status = 'PENDING' AND content_version = :reviewed_version``
    is evaluated by the database against the *current* row while we hold its
    lock, so a decision taken on content that has since been withdrawn or
    edited affects zero rows and is refused (LIST-7).
    """
    lock_user_rows_for_share([ops.pk])
    listing = _lock_listing(listing_id)

    updated = Listing.objects.filter(
        pk=listing.pk,
        moderation_status=ModerationStatus.PENDING,
        content_version=reviewed_version,
    ).update(
        moderation_status=ModerationStatus.APPROVED,
        reviewed_by=ops,
        reviewed_at=db_now(),
        rejection_reason="",
    )
    if not updated:
        raise ReviewConflict

    listing.refresh_from_db()
    _apply_r1(listing)
    return listing


@transaction.atomic
def reject_listing(
    *,
    listing_id,
    ops,
    reason: str,
    reviewed_version: int,
) -> Listing:
    """PENDING -> REJECTED, reason required, sale axis untouched."""
    if not reason.strip():
        raise ListingIncomplete("A rejection reason is required.")

    lock_user_rows_for_share([ops.pk])
    listing = _lock_listing(listing_id)

    updated = Listing.objects.filter(
        pk=listing.pk,
        moderation_status=ModerationStatus.PENDING,
        content_version=reviewed_version,
    ).update(
        moderation_status=ModerationStatus.REJECTED,
        reviewed_by=ops,
        reviewed_at=db_now(),
        rejection_reason=reason,
    )
    if not updated:
        raise ReviewConflict

    listing.refresh_from_db()
    return listing


def _apply_r1(listing: Listing) -> bool:
    """R1: list the listing if, and only if, it is allowed to be listed.

    Called with the listing row locked. Requires the just-set ``APPROVED``
    state, ``OFF_SHELF``, not operator-hidden and no slot holder. Returns
    whether the listing was listed.
    """
    if listing.sale_status != SaleStatus.OFF_SHELF:
        return False
    if listing.ops_hidden:
        return False
    if slot_held_by_other(listing.pk):
        return False

    Listing.objects.filter(pk=listing.pk).update(sale_status=SaleStatus.ON_SALE)
    listing.sale_status = SaleStatus.ON_SALE
    return True


@transaction.atomic
def hide_listing(*, listing_id, ops, reason: str) -> Listing:
    """Set ``ops_hidden``. The sale axis is deliberately not touched.

    LIST-5: hiding must not erase ``SOLD``, and it must not be a way to freeze
    an order (that would manufacture a freeze, INV-9). Visibility drops because
    ``publicly_visible`` includes ``NOT ops_hidden`` - not because the sale
    status moved.
    """
    if not reason.strip():
        raise ListingIncomplete("A reason is required to hide a listing.")

    lock_user_rows_for_share([ops.pk])
    listing = _lock_listing(listing_id)
    if listing.ops_hidden:
        raise InvalidListingTransition("This listing is already hidden.")

    listing.ops_hidden = True
    listing.ops_hidden_reason = reason
    listing.ops_hidden_at = db_now()
    listing.ops_hidden_by = ops
    listing.save(
        update_fields=[
            "ops_hidden",
            "ops_hidden_reason",
            "ops_hidden_at",
            "ops_hidden_by",
            "updated_at",
        ],
    )
    return listing


@transaction.atomic
def unhide_listing(*, listing_id, ops) -> Listing:
    """Clear ``ops_hidden``. The sale axis is again not touched.

    "Visibility recovers per R2" is read as *the visibility predicate* (5.3)
    recovering, not as a sale-axis rewrite. Rewriting the sale axis here would
    mean an operator hide/unhide pair silently re-listed a listing the seller
    had deliberately taken off the shelf.
    """
    lock_user_rows_for_share([ops.pk])
    listing = _lock_listing(listing_id)
    if not listing.ops_hidden:
        raise InvalidListingTransition("This listing is not hidden.")

    listing.ops_hidden = False
    listing.ops_hidden_reason = ""
    listing.ops_hidden_at = None
    listing.ops_hidden_by = None
    listing.save(
        update_fields=[
            "ops_hidden",
            "ops_hidden_reason",
            "ops_hidden_at",
            "ops_hidden_by",
            "updated_at",
        ],
    )
    return listing


# --------------------------------------------------------------------------- #
# favourites
# --------------------------------------------------------------------------- #


def add_favorite(*, user, listing_id) -> bool:
    """Idempotent. Returns whether a new row was created.

    Readable listings only: favouriting a listing that is not public would let
    a client confirm which ids exist, and would leave a favourite that can
    never be displayed. Unverified users may favourite (权限矩阵脚注 10) -
    the gate here is authentication plus an active account, not verification.
    """
    listing = Listing.objects.filter(pk=listing_id).filter(publicly_visible_q()).first()
    if listing is None:
        return None
    _, created = Favorite.objects.get_or_create(user=user, listing=listing)
    return created


def remove_favorite(*, user, listing_id) -> bool:
    """Idempotent. Returns whether a row was removed."""
    deleted, _ = Favorite.objects.filter(user=user, listing_id=listing_id).delete()
    return bool(deleted)


__all__ = [
    "ImageBindingRejected",
    "InvalidListingTransition",
    "ListingActionDenied",
    "ListingIncomplete",
    "ListingSlotHeld",
    "NotListingOwner",
    "ReviewConflict",
    "TooManyImages",
    "add_favorite",
    "apply_content",
    "approve_listing",
    "bind_images",
    "create_listing",
    "delete_draft",
    "hide_listing",
    "reject_listing",
    "remove_favorite",
    "submit_listing",
    "take_off_shelf",
    "unhide_listing",
    "update_listing",
    "withdraw_submission",
]
