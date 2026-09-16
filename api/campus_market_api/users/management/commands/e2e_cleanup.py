"""Delete exactly one E2E run's data, and prove that is all it deleted.

The command this pairs with (``e2e_create_admin``) only ever creates accounts
under a run-scoped address prefix, so deleting by that prefix is exact: it can
reach this run's accounts and cannot reach anything else. Three things hold that
up, and all three are checked rather than assumed.

* **The prefix is the only handle.** Every account a run creates is named
  ``e2e-<encoded run id>-...``; nothing is deleted because it "looks like test
  data". The encoding is what makes the handle exact - see ``encode_run_id``.
* **The database has to be one this command is allowed to touch.** The
  ``ALLOW_E2E_TEST_HELPERS`` flag is the primary gate - it is on in exactly one
  settings module - and the fresh-name check below catches the one mistake the
  flag cannot: a shell that exported ``DJANGO_SETTINGS_MODULE`` for a settings
  module whose database is not disposable.
* **Zero leftovers, asserted.** After deleting, the command re-runs the same
  lookups. If anything survived - a protected row, a file, a listing whose
  seller was already gone - it says so and exits non-zero, because a cleanup
  that reports success while leaving data behind is worse than one that fails.

What it does not touch: categories and any other reference data, which are not
run-scoped and would not be re-created by the next run. In the isolated E2E
database there is nothing else to find; in a shared one this command does not
run at all.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from dataclasses import field

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Q

from campus_market_api.listings.models import Favorite
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ListingImage
from campus_market_api.messaging.models import Conversation
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.storage import get_private_storage
from campus_market_api.users.models import User

RUN_ID_ENV = "E2E_RUN_ID"

# Every account a run creates carries this. It is also what makes deletion
# exact, which is why ``e2e_create_admin`` refuses an address without it.
PREFIX = "e2e-"

# A run id is a label, not data: letters, digits, and the hyphen a timestamp or
# a UUID carries. The charset is exactly what survives a trip through an email
# address's local part - which is where the run id goes, because the address is
# the only thing that ties an account to its run. A dot can appear in an address
# but not twice in a row, and a colon cannot appear at all, so neither is a run
# id character here: an id that produced an address the mail validator rejects
# would be an account under a name cleanup could not reconstruct.
#
# ``_`` is excluded because it is the escape (see ``encode_run_id``), and ``%``
# because the prefix goes into a LIKE query - Django escapes LIKE
# metacharacters, but a run id that could not be matched literally is a run id
# whose cleanup cannot be reasoned about.
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")

# Databases that belong to someone else. This is a denylist of the names this
# project actually uses, not an allowlist of a naming convention: an E2E
# database may be called anything, but it is never one of these.
SHARED_DATABASE_NAMES = frozenset(
    {"campus_market_dev", "campus_market_api", "campus_market_test", "postgres"},
)


def validate_run_id(run_id: str) -> str:
    """Return ``run_id`` normalised for use as an exact prefix, else explain.

    Normalised to lower case, and that is a correctness requirement rather than
    tidiness. The prefix becomes an email address, addresses are stored
    lower-cased (``AccountAdapter.clean_email``), and Django looks a user up by
    exact match on the address - so a run id with an upper-case letter in it
    would build a prefix that matches the *stored* address only by accident.
    Folding case here means create and cleanup cannot disagree about which
    accounts belong to a run, whichever spelling the caller used.
    """
    if not run_id:
        raise CommandError(
            f"A run id is required: pass --run-id or set {RUN_ID_ENV}.",
        )
    if not RUN_ID_PATTERN.match(run_id):
        raise CommandError(
            f"Run id {run_id!r} is not usable as a cleanup prefix. Allowed: "
            "letters, digits and hyphen, starting with a letter or digit, at "
            "most 64 characters. (A run id travels inside an email address, so "
            "dots, colons and underscores are not available.)",
        )
    return run_id.lower()


def encode_run_id(run_id: str) -> str:
    """Return the form of ``run_id`` that goes into an address.

    Every hyphen becomes an underscore, and that single substitution is what
    makes prefix matching mean "this run" rather than "this run or one of its
    neighbours". The prefix is ``e2e-<run id>-``, so with hyphens left as they
    are, run ``a`` builds ``e2e-a-`` and run ``a-b`` builds ``e2e-a-b-`` - whose
    accounts *do* start with ``e2e-a-``. Run ``a``'s cleanup would then delete
    run ``a-b``'s accounts, and no amount of care at the call site fixes it,
    because the two runs' address spaces genuinely overlap.

    Encoding removes the overlap rather than papering over it. The encoded run
    id contains no hyphen, so the hyphen that closes the prefix is the first
    hyphen after ``e2e-``, and the run id is therefore unambiguous: the string
    ``e2e-<E(x)>-`` is a prefix of ``e2e-<E(y)>-`` only when ``x == y``. If
    ``E(x)`` were shorter than ``E(y)``, the next character of ``E(y)`` would
    have to be the closing hyphen, which ``E(y)`` does not contain; equal
    lengths then give ``E(x) == E(y)``, and the substitution is injective
    because a run id may not contain the underscore it maps onto.

    Case is already folded by ``validate_run_id``, so callers pass that result.
    """
    return run_id.replace("-", "_")


def run_prefix(run_id: str) -> str:
    """The address prefix that belongs to exactly one run, and to no other."""
    return f"{PREFIX}{encode_run_id(run_id)}-"


@dataclass
class RunData:
    """What one run left behind, as ids.

    Ids are collected first and the rows deleted afterwards, because the queries
    that find them stop working the moment the first delete lands - and the
    same queries are re-run at the end to prove the deletion was complete.
    """

    prefix: str
    user_ids: list[int] = field(default_factory=list)
    listing_ids: list[str] = field(default_factory=list)
    conversation_ids: list[str] = field(default_factory=list)
    upload_ids: list[str] = field(default_factory=list)
    storage_keys: list[str] = field(default_factory=list)
    session_ids: list[str] = field(default_factory=list)
    blocked_upload_ids: list[str] = field(default_factory=list)

    @classmethod
    def collect(cls, prefix: str) -> RunData:
        data = cls(prefix=prefix)

        # Both tables, because an account can be found by the address it logs in
        # with even if a second, differently-named address is its primary one.
        user_ids = set(
            User.objects.filter(email__istartswith=prefix).values_list("id", flat=True),
        )
        user_ids |= set(
            EmailAddress.objects.filter(email__istartswith=prefix).values_list(
                "user_id",
                flat=True,
            ),
        )
        data.user_ids = sorted(user_ids)
        if not data.user_ids:
            return data

        data.listing_ids = list(
            Listing.objects.filter(seller_id__in=data.user_ids).values_list(
                "id",
                flat=True,
            ),
        )
        # Conversations this run participated in or whose listing it owns. They
        # are PROTECT-ed references on both sides, so they must be deleted before
        # the listings and the accounts they hang off (see the delete order
        # below) - otherwise a run that opened any chat would not clean up.
        data.conversation_ids = list(
            Conversation.objects.filter(
                Q(buyer_id__in=data.user_ids)
                | Q(seller_id__in=data.user_ids)
                | Q(listing_id__in=data.listing_ids),
            ).values_list("id", flat=True),
        )
        uploads = Upload.objects.filter(owner_id__in=data.user_ids)
        data.upload_ids = list(uploads.values_list("id", flat=True))
        # An upload bound to a listing image cannot be deleted while that image
        # exists (the FK is RESTRICT on purpose), and deleting its owner would
        # fail for the same reason. Find those before touching anything, so the
        # command fails with a name rather than a ProtectedError halfway through.
        #
        # "Bound outside this run" is the whole condition, and the ``exclude``
        # is what makes it that rather than merely "bound". The deletion below
        # removes this run's listings first, which cascades their images and so
        # releases every upload the run bound to its *own* listings - that is
        # the normal case, an ordinary run with an ordinary photo attached. The
        # first version of this query left the ``exclude`` out and refused every
        # run that uploaded an image, reporting the reason as a broken
        # invariant. The unit tests missed it because they only ever built the
        # true positive (a bystander's listing holding the run's upload); the
        # false positive needs a run's own listing, which is what a real run
        # has.
        data.blocked_upload_ids = list(
            uploads.filter(listing_images__isnull=False)
            .exclude(listing_images__listing_id__in=data.listing_ids)
            .values_list("id", flat=True)
            .distinct(),
        )
        data.storage_keys = list(uploads.values_list("storage_key", flat=True))
        data.session_ids = _sessions_of(data.user_ids)
        return data

    @property
    def is_empty(self) -> bool:
        return not self.user_ids

    def counts(self) -> dict[str, int]:
        return {
            "users": len(self.user_ids),
            "listings": len(self.listing_ids),
            "listing_images": self._listing_image_count(),
            "conversations": len(self.conversation_ids),
            "uploads": len(self.upload_ids),
            "sessions": len(self.session_ids),
        }

    def _listing_image_count(self) -> int:
        if not self.listing_ids:
            return 0
        return ListingImage.objects.filter(listing_id__in=self.listing_ids).count()


def _sessions_of(user_ids: list[int]) -> list[str]:
    """Session keys belonging to ``user_ids``.

    ``django_session`` has no foreign key to the user table - the id lives
    inside the encoded payload - so this is the one leftover that a prefix
    lookup cannot find. Decoding the payload is the only way to see it, and
    leaving rows behind that name a deleted account is exactly the sort of
    residue this command exists to prevent.
    """
    wanted = {str(user_id) for user_id in user_ids}
    keys = []
    for session in Session.objects.all().only("session_key", "session_data"):
        try:
            payload = session.get_decoded()
        except Exception:  # noqa: BLE001, S112 - an undecodable session is not ours to judge
            continue
        if payload.get("_auth_user_id") in wanted:
            keys.append(session.session_key)
    return keys


class Command(BaseCommand):
    help = (
        "Delete one isolated E2E run's accounts and everything they own. "
        "Requires ALLOW_E2E_TEST_HELPERS."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--run-id",
            default="",
            help=f"The run to clean up. Defaults to ${RUN_ID_ENV}.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be deleted and stop.",
        )

    def handle(self, *args, **options):
        if not settings.ALLOW_E2E_TEST_HELPERS:
            raise CommandError(
                "ALLOW_E2E_TEST_HELPERS is off. This command deletes accounts "
                "and their data, so it only runs against a disposable database "
                "- use DJANGO_SETTINGS_MODULE=config.settings.e2e.",
            )

        database = settings.DATABASES["default"]["NAME"]
        if database in SHARED_DATABASE_NAMES:
            raise CommandError(
                f"Refusing to clean up: the default database is {database!r}, "
                "which is a shared development database, not a disposable E2E "
                "one. Check DJANGO_SETTINGS_MODULE and E2E_DATABASE_URL.",
            )

        run_id = validate_run_id(options["run_id"] or os.environ.get(RUN_ID_ENV, ""))
        prefix = run_prefix(run_id)

        before = RunData.collect(prefix)
        self.stdout.write(
            f"Run {run_id!r}: prefix {prefix!r} in database {database!r} "
            f"on {settings.DATABASES['default'].get('HOST') or 'localhost'}.",
        )
        for name, count in before.counts().items():
            self.stdout.write(f"  {name}: {count}")

        if before.is_empty:
            self.stdout.write("Nothing matched this run's prefix.")
            return

        if before.blocked_upload_ids:
            raise CommandError(
                "Refusing to delete: uploads "
                f"{', '.join(str(i) for i in before.blocked_upload_ids)} are "
                "still bound to a listing image outside this run. The upload "
                "policy binds an upload only to its owner's listing, so this "
                "means that invariant is broken - investigate before cleaning "
                "up, because deleting the owners would fail anyway.",
            )

        if options["dry_run"]:
            self.stdout.write("Dry run: nothing deleted.")
            return

        with transaction.atomic():
            # Conversations first: their listing, buyer and seller are PROTECT-ed
            # references, so they have to go before the listings and accounts
            # they point at. Deleting a conversation cascades its members and
            # messages, which is what releases the chat attachments below.
            Conversation.objects.filter(id__in=before.conversation_ids).delete()
            # Listings next: ``Listing.seller`` is PROTECT, so the owner cannot
            # go before the listings do. This also cascades the listing images
            # and the favorites on them, which is what releases the uploads
            # below.
            Listing.objects.filter(id__in=before.listing_ids).delete()
            Favorite.objects.filter(user_id__in=before.user_ids).delete()
            Upload.objects.filter(id__in=before.upload_ids).delete()
            Session.objects.filter(session_key__in=before.session_ids).delete()
            deleted_users = User.objects.filter(id__in=before.user_ids).delete()[0]

        # Files after the commit: the rows are the source of truth, and an
        # orphan file in a temporary directory is a smaller problem than a
        # rolled-back transaction whose files are already gone.
        storage = get_private_storage()
        files = 0
        for key in before.storage_keys:
            storage.delete(key)
            files += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {deleted_users} rows across "
                f"{len(before.user_ids)} accounts, "
                f"{len(before.listing_ids)} listings and "
                f"{files} stored files.",
            ),
        )

        self._assert_nothing_left(prefix, before)

    def _assert_nothing_left(self, prefix: str, before: RunData) -> None:
        """Re-run the collection and refuse to report success if anything survived."""
        after = RunData.collect(prefix)
        storage = get_private_storage()
        leftover_files = [key for key in before.storage_keys if storage.exists(key)]
        if not after.is_empty or leftover_files:
            raise CommandError(
                "Cleanup is incomplete. Still present: "
                f"{after.counts()} files={leftover_files}.",
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Verified: nothing matching {prefix!r} remains, and no stored "
                "file from this run is left on disk.",
            ),
        )
