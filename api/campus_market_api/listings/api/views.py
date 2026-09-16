"""Listing endpoints.

Every state-changing action is a thin wrapper: resolve the object through the
queryset the *caller* is allowed to see, hand the ids to a service, translate
the service's refusal into the project's error envelope. No endpoint writes a
status field directly.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Exists
from django.db.models import OuterRef
from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiTypes
from drf_spectacular.utils import extend_schema
from drf_spectacular.utils import extend_schema_view
from rest_framework import mixins
from rest_framework import status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from campus_market_api.core.errors import DomainError
from campus_market_api.core.permissions import IsActiveAccount
from campus_market_api.core.permissions import IsVerifiedActiveUser
from campus_market_api.listings import services
from campus_market_api.listings.models import Category
from campus_market_api.listings.models import Favorite
from campus_market_api.listings.models import Listing
from campus_market_api.listings.visibility import browse_queryset
from campus_market_api.listings.visibility import listings_visible_to

from .serializers import CategorySerializer
from .serializers import ListingDetailSerializer
from .serializers import ListingListQuerySerializer
from .serializers import ListingWriteSerializer


class ListingActionDeniedError(DomainError):
    """A refused domain action is a client error, not a server fault.

    The service's reason (``not_listing_owner``, ``invalid_transition``,
    ``listing_incomplete``, ...) is reported as the envelope's ``code``, because
    several of these share a 400 and the client has to tell them apart.
    """

    status_code = status.HTTP_400_BAD_REQUEST


class ListingConflictError(ListingActionDeniedError):
    """A concurrent edit/review raced us. Retryable, so it is a 409."""

    status_code = status.HTTP_409_CONFLICT


_CONFLICT_CODES = {"review_conflict", "listing_slot_held"}


def raise_denied(exc: services.ListingActionDenied) -> None:
    """Translate a service refusal, keeping the specific code and message."""
    error_class = (
        ListingConflictError
        if getattr(exc, "code", "") in _CONFLICT_CODES
        else ListingActionDeniedError
    )
    raise error_class(detail=str(exc.detail), code=exc.code) from exc


class CategoryListView(ListAPIView):
    """``GET /api/v1/categories/`` - flat ``[{id,name}]``, public."""

    serializer_class = CategorySerializer
    permission_classes = [AllowAny]
    pagination_class = None
    queryset = Category.objects.filter(is_active=True)


@extend_schema_view(
    # An edit answers with the same representation a read does: the service
    # returns the refreshed row and ``_detail_response`` serialises it. The
    # write serializer is the *request* shape only, and without this the schema
    # advertises it as the response as well - a generated client would then
    # expect six fields after a PATCH and get fifteen. Only ``responses`` is
    # overridden: the request body still comes from the write serializer, and
    # for PATCH spectacular still marks every field optional.
    update=extend_schema(responses={200: ListingDetailSerializer}),
    partial_update=extend_schema(responses={200: ListingDetailSerializer}),
    # The browse filters are read straight off the query string in
    # ``filter_queryset`` - ``q``, ``category``, ``seller``, ``sort`` - so
    # nothing derives them from the view and the schema would otherwise
    # advertise the globally configured ``ordering`` parameter instead. That
    # one is inert here (the override never calls ``super().filter_queryset()``),
    # and a client that sent it would silently get ``newest``: the declared
    # parameters have to be the ones the endpoint actually honours.
    list=extend_schema(
        parameters=[
            ListingListQuerySerializer,
            # Drops the auto-derived ``ordering`` described above. Filtering it
            # out rather than leaving it in: advertising a parameter the server
            # ignores is how a generated client ends up relying on a sort that
            # does not happen.
            OpenApiParameter(
                name="ordering",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                exclude=True,
            ),
        ],
    ),
)
class ListingViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = ListingDetailSerializer

    def get_serializer_class(self):
        if self.action in {"create", "update", "partial_update"}:
            return ListingWriteSerializer
        return ListingDetailSerializer

    def get_permissions(self):
        if self.action in {"list", "retrieve"}:
            return []
        if self.action == "favorite":
            # Favouriting is a private, low-risk action, so an unverified but
            # signed-in user may do it (权限矩阵脚注 10). A banned one may not.
            return [IsAuthenticated(), IsActiveAccount()]
        return [IsVerifiedActiveUser()]

    # -- reads ------------------------------------------------------------- #

    # Actions that address one listing the caller already has some relation to
    # (owner, operator, or reader of a public one). Everything else is the
    # browse list.
    DETAIL_ACTIONS = frozenset(
        {
            "retrieve",
            "update",
            "partial_update",
            "destroy",
            "submit",
            "withdraw",
            "off_shelf",
            "favorite",
        },
    )

    def get_queryset(self):
        """Detail actions see the caller's own view of the world; list does not.

        ``?seller=`` filters *within* the browsable set. It must not be a way
        to read a banned seller's listings or a draft that happens to have a
        matching seller id (contract: "filter seller optional MUST NOT broaden
        visibility").
        """
        if self.action in self.DETAIL_ACTIONS:
            base = (
                listings_visible_to(self.request.user)
                .select_related("category", "seller")
                .prefetch_related("images")
            )
        else:
            base = browse_queryset()
        return self._with_favorite_flag(base)

    def get_object(self):
        """A malformed id is a 404, not a 500.

        ``pk`` is a UUID column, so ``/listings/not-a-uuid/`` would otherwise
        raise Django's ``ValidationError`` inside the lookup and surface as a
        server error.
        """
        try:
            return super().get_object()
        except (ValueError, DjangoValidationError) as exc:
            raise Http404 from exc

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "request": self.request}

    def filter_queryset(self, queryset):
        if self.action != "list":
            return queryset

        params = ListingListQuerySerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        data = params.validated_data

        if q := data.get("q"):
            queryset = queryset.filter(
                Q(title__icontains=q) | Q(description__icontains=q),
            )
        if category := data.get("category"):
            queryset = queryset.filter(category_id=category)
        if seller := data.get("seller"):
            queryset = queryset.filter(seller_id=seller)

        sort = data.get("sort", ListingListQuerySerializer.SORT_NEWEST)
        ordering = {
            ListingListQuerySerializer.SORT_NEWEST: ["-created_at"],
            ListingListQuerySerializer.SORT_PRICE_ASC: ["price_cents", "-created_at"],
            ListingListQuerySerializer.SORT_PRICE_DESC: ["-price_cents", "-created_at"],
        }[sort]
        return queryset.order_by(*ordering)

    def _with_favorite_flag(self, queryset):
        user = self.request.user
        if not (user and user.is_authenticated):
            return queryset
        return queryset.annotate(
            is_favorite=Exists(
                Favorite.objects.filter(listing=OuterRef("pk"), user=user),
            ),
        )

    def _detail_response(self, listing, *, code=status.HTTP_200_OK) -> Response:
        """Reload one listing through the caller's queryset and serialise it."""
        refreshed = self._with_favorite_flag(
            Listing.objects.filter(pk=listing.pk)
            .select_related("category", "seller")
            .prefetch_related("images"),
        ).get()
        return Response(
            ListingDetailSerializer(
                refreshed,
                context=self.get_serializer_context(),
            ).data,
            status=code,
        )

    # -- writes ------------------------------------------------------------ #

    @extend_schema(
        request=ListingWriteSerializer,
        responses={201: ListingDetailSerializer},
        description="Create a draft. Nothing is public until an operator approves it.",
    )
    def create(self, request, *args, **kwargs):
        payload = self.get_serializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = dict(payload.validated_data)
        upload_ids = data.pop("images", None) or []
        try:
            listing = services.create_listing(
                seller=request.user,
                data=data,
                upload_ids=upload_ids,
            )
        except services.ListingActionDenied as exc:
            raise_denied(exc)
        return self._detail_response(listing, code=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        payload = self.get_serializer(data=request.data, partial=partial)
        payload.is_valid(raise_exception=True)
        data = dict(payload.validated_data)
        upload_ids = data.pop("images", None)
        try:
            listing = services.update_listing(
                listing_id=instance.pk,
                actor=request.user,
                data=data,
                upload_ids=upload_ids,
            )
        except services.ListingActionDenied as exc:
            raise_denied(exc)
        return self._detail_response(listing)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            services.delete_draft(listing_id=instance.pk, actor=request.user)
        except services.ListingActionDenied as exc:
            raise_denied(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    # -- state actions ----------------------------------------------------- #

    @extend_schema(request=None, responses={200: ListingDetailSerializer})
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._state_action(services.submit_listing, request)

    @extend_schema(request=None, responses={200: ListingDetailSerializer})
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        return self._state_action(services.withdraw_submission, request)

    @extend_schema(request=None, responses={200: ListingDetailSerializer})
    @action(detail=True, methods=["post"], url_path="off-shelf")
    def off_shelf(self, request, pk=None):
        return self._state_action(services.take_off_shelf, request)

    def _state_action(self, service, request, **extra) -> Response:
        instance = self.get_object()
        try:
            listing = service(listing_id=instance.pk, actor=request.user, **extra)
        except services.ListingActionDenied as exc:
            raise_denied(exc)
        return self._detail_response(listing)

    # -- favourites -------------------------------------------------------- #

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["post", "delete"])
    def favorite(self, request, pk=None):
        """Idempotent in both directions: the second POST is a no-op 204.

        Both directions resolve the listing through the caller's visible
        queryset, so a stranger cannot use this endpoint to learn that a
        hidden listing exists.
        """
        instance = self.get_object()
        if request.method == "POST":
            services.add_favorite(user=request.user, listing_id=instance.pk)
        else:
            services.remove_favorite(user=request.user, listing_id=instance.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyListingsView(ListAPIView):
    """``GET /api/v1/mine/listings/`` - the seller's own rows at any state.

    Reading your own listings is not a trading action, so it needs a session
    rather than a verified address: an account whose verification lapsed must
    still be able to see what it published.
    """

    serializer_class = ListingDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            # Schema generation builds every view's queryset without a request
            # to build it from, so this one cannot be evaluated. The guard is
            # drf-spectacular's documented signal for that, and returning an
            # empty queryset of the right model keeps the schema exact - without
            # it the endpoint is documented as an untyped list.
            return Listing.objects.none()
        return (
            Listing.objects.filter(seller=self.request.user)
            .select_related("category", "seller")
            .prefetch_related("images")
            .order_by("-created_at")
        )


class MyFavoritesView(ListAPIView):
    """``GET /api/v1/favorites/`` - favourites that are still readable.

    A favourite whose listing has since been hidden or taken off the shelf
    drops out of the list rather than being shown as a broken card, and the
    favourite row itself is left alone so the listing reappears if it becomes
    public again.
    """

    serializer_class = ListingDetailSerializer
    permission_classes = [IsAuthenticated, IsActiveAccount]

    def get_queryset(self):
        # Local because ``visibility`` imports this module's models; a
        # module-scope import here would close the cycle. Bound to the module
        # rather than to the one function so the line stays readable.
        from campus_market_api.listings import visibility  # noqa: PLC0415

        if getattr(self, "swagger_fake_view", False):
            # See MyListingsView.get_queryset: no request, so no user to filter
            # by, and the schema is generated from the model instead.
            return Listing.objects.none()
        return (
            Listing.objects.filter(favorited_by__user=self.request.user)
            .filter(visibility.publicly_visible_q())
            .select_related("category", "seller")
            .prefetch_related("images")
            .annotate(
                is_favorite=Exists(
                    Favorite.objects.filter(
                        listing=OuterRef("pk"),
                        user=self.request.user,
                    ),
                ),
            )
            .order_by("-favorited_by__created_at")
        )
