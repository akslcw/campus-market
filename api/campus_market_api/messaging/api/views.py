"""Messaging HTTP surface.

Non-members receive ``404 not_found`` for any conversation read or write - the
same answer as a conversation that does not exist - so probing ids cannot
reveal another user's conversations (DR-06, 裁决 2). Membership is decided by
the queryset every view here uses, never by a client-supplied participant list.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from drf_spectacular.utils import inline_serializer
from rest_framework import serializers
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from campus_market_api.core.errors import DomainError
from campus_market_api.core.pagination import StandardPagination
from campus_market_api.core.permissions import IsActiveAccount
from campus_market_api.core.permissions import IsVerifiedActiveUser
from campus_market_api.listings.visibility import listings_visible_to
from campus_market_api.messaging import services
from campus_market_api.messaging.models import Conversation
from campus_market_api.messaging.models import ConversationMember
from campus_market_api.messaging.models import Message
from campus_market_api.messaging.services import MessagingDenied

from .serializers import ConversationCreateSerializer
from .serializers import ConversationSerializer
from .serializers import MessageCreateSerializer
from .serializers import MessagePageSerializer
from .serializers import MessageSerializer
from .serializers import ReadResultSerializer
from .serializers import ReadSerializer
from .serializers import serialize_message


class MessagingActionDeniedError(DomainError):
    status_code = status.HTTP_400_BAD_REQUEST


class MessagingForbiddenError(DomainError):
    status_code = status.HTTP_403_FORBIDDEN


class MessagingNotFoundError(DomainError):
    status_code = status.HTTP_404_NOT_FOUND


class MessagingConflictError(DomainError):
    status_code = status.HTTP_409_CONFLICT


_ERROR_BY_STATUS = {
    400: MessagingActionDeniedError,
    403: MessagingForbiddenError,
    404: MessagingNotFoundError,
    409: MessagingConflictError,
}


def _denied(exc: MessagingDenied) -> None:
    error_class = _ERROR_BY_STATUS.get(
        getattr(exc, "status_code", 400),
        MessagingActionDeniedError,
    )
    raise error_class(detail=exc.detail, code=exc.code)


def _invalid_cursor() -> DomainError:
    return MessagingActionDeniedError(
        detail="Invalid pagination cursor.",
        code="invalid_cursor",
    )


def _member_conversation(pk, user) -> Conversation:
    try:
        return (
            Conversation.objects.filter(members__user=user)
            .select_related("buyer", "seller", "cover", "listing")
            .get(pk=pk)
        )
    except (Conversation.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise Http404 from exc


def _parse_cursor(params) -> tuple[int | None, int | None, int]:
    after = params.get("after")
    before = params.get("before")
    if after is not None and before is not None:
        raise _invalid_cursor()

    def _positive(name: str, raw) -> int | None:
        if raw is None:
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise _invalid_cursor() from exc
        if value < 1:
            raise _invalid_cursor()
        return value

    after = _positive("after", after)
    before = _positive("before", before)

    limit_raw = params.get("limit")
    if limit_raw is None:
        limit = settings.MESSAGE_PAGE_LIMIT
    else:
        try:
            limit = int(limit_raw)
        except (TypeError, ValueError) as exc:
            raise _invalid_cursor() from exc
        if limit < 1 or limit > settings.MESSAGE_PAGE_LIMIT:
            raise _invalid_cursor()
    return after, before, limit


def serialize_conversation(conversation: Conversation, user) -> dict:
    member = ConversationMember.objects.get(conversation=conversation, user=user)
    unread = (
        Message.objects.filter(conversation=conversation, seq__gt=member.last_read_seq)
        .exclude(sender=user)
        .count()
    )
    last = Message.objects.filter(conversation=conversation).order_by("-seq").first()
    other = (
        conversation.seller if conversation.buyer_id == user.pk else conversation.buyer
    )
    cover_url = None
    if conversation.cover_id is not None:
        cover_url = reverse(
            "api_v1:uploads:upload-content",
            kwargs={"pk": conversation.cover_id},
        )
    return {
        "id": str(conversation.pk),
        "listing": {
            "id": str(conversation.listing_id),
            "title": conversation.listing_title,
            "cover": cover_url,
        },
        "other_user": {"id": other.pk, "nickname": other.display_name},
        "unread_count": unread,
        "last_message": (
            {
                "seq": last.seq,
                "sender_id": last.sender_id,
                "text": last.body,
                "created_at": last.created_at,
            }
            if last is not None
            else None
        ),
        "last_seq": conversation.next_seq - 1,
    }


_CONVERSATION_PAGE = inline_serializer(
    name="ConversationPage",
    fields={
        "count": serializers.IntegerField(),
        "next": serializers.CharField(allow_null=True),
        "previous": serializers.CharField(allow_null=True),
        "results": ConversationSerializer(many=True),
    },
)


class ConversationListCreateView(APIView):
    """``GET/POST /api/v1/conversations/``."""

    def get_permissions(self):
        if self.request.method == "POST":
            # Starting a conversation is a trading communication (裁决 3).
            return [IsVerifiedActiveUser()]
        return [IsAuthenticated(), IsActiveAccount()]

    @extend_schema(
        responses={200: _CONVERSATION_PAGE}, operation_id="conversations_list"
    )
    def get(self, request):
        conversations = (
            Conversation.objects.filter(members__user=request.user)
            .select_related("buyer", "seller", "cover", "listing")
            .order_by("-updated_at")
        )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(conversations, request, view=self)
        data = [serialize_conversation(c, request.user) for c in page]
        return paginator.get_paginated_response(data)

    @extend_schema(
        request=ConversationCreateSerializer,
        responses={200: ConversationSerializer, 201: ConversationSerializer},
        operation_id="conversations_create",
    )
    def post(self, request):
        payload = ConversationCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        listing_id = payload.validated_data["listing"]

        listing = listings_visible_to(request.user).filter(pk=listing_id).first()
        if listing is None:
            raise Http404

        try:
            conversation, created = services.open_conversation(
                buyer=request.user,
                listing_id=listing.pk,
            )
        except MessagingDenied as exc:
            _denied(exc)

        return Response(
            serialize_conversation(conversation, request.user),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConversationDetailView(APIView):
    permission_classes = [IsAuthenticated, IsActiveAccount]

    @extend_schema(
        responses={200: ConversationSerializer}, operation_id="conversations_retrieve"
    )
    def get(self, request, pk):
        conversation = _member_conversation(pk, request.user)
        return Response(serialize_conversation(conversation, request.user))


class MessageListCreateView(APIView):
    """``GET/POST /api/v1/conversations/{id}/messages/``."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsVerifiedActiveUser()]
        return [IsAuthenticated(), IsActiveAccount()]

    @extend_schema(responses={200: MessagePageSerializer})
    def get(self, request, pk):
        conversation = _member_conversation(pk, request.user)
        after, before, limit = _parse_cursor(request.query_params)
        items, has_more, first_seq, last_seq = services.list_messages(
            conversation=conversation,
            after=after,
            before=before,
            limit=limit,
        )

        return Response(
            {
                "items": [serialize_message(m) for m in items],
                "has_more": has_more,
                "first_seq": first_seq,
                "last_seq": last_seq,
            },
        )

    @extend_schema(request=MessageCreateSerializer, responses={201: MessageSerializer})
    def post(self, request, pk):
        conversation = _member_conversation(pk, request.user)
        payload = MessageCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)

        try:
            message = services.send_message(
                conversation=conversation,
                sender=request.user,
                client_id=payload.validated_data["client_id"],
                text=payload.validated_data.get("text") or "",
                attachment_id=payload.validated_data.get("attachment"),
            )
        except MessagingDenied as exc:
            _denied(exc)

        return Response(serialize_message(message), status=status.HTTP_201_CREATED)


class ConversationReadView(APIView):
    permission_classes = [IsAuthenticated, IsActiveAccount]

    @extend_schema(request=ReadSerializer, responses={200: ReadResultSerializer})
    def post(self, request, pk):
        conversation = _member_conversation(pk, request.user)
        payload = ReadSerializer(data=request.data)
        payload.is_valid(raise_exception=True)

        try:
            last_read = services.mark_read(
                conversation=conversation,
                user=request.user,
                message_id=payload.validated_data["message_id"],
            )
        except MessagingDenied as exc:
            _denied(exc)

        return Response({"last_read_seq": last_read})


__all__ = [
    "ConversationDetailView",
    "ConversationListCreateView",
    "ConversationReadView",
    "MessageListCreateView",
]
