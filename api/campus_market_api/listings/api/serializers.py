"""Serialisers: shape and validate, never decide.

Two things are deliberately *not* here:

* No writable ``moderation_status``/``sale_status``. A client that could set
  them would be publishing without review.
* No permission decision. ``rejection_reason`` and the ``images`` urls are
  filtered by the view, which knows who is asking; a serializer that had to
  ask "who is this for?" would end up being called from somewhere that forgot
  to say.
"""

from __future__ import annotations

from django.urls import reverse
from rest_framework import serializers

from campus_market_api.listings.models import Category
from campus_market_api.listings.models import Listing
from campus_market_api.listings.models import ListingCondition
from campus_market_api.listings.models import ListingImage


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]
        read_only_fields = fields


class ListingImageSerializer(serializers.ModelSerializer):
    """``{id, url}`` - the upload id and where to fetch its bytes."""

    id = serializers.UUIDField(source="upload_id", read_only=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = ListingImage
        fields = ["id", "url"]
        read_only_fields = fields

    def get_url(self, obj: ListingImage) -> str:
        return reverse(
            "api_v1:uploads:upload-content",
            kwargs={"pk": obj.upload_id},
        )


class SellerSerializer(serializers.Serializer):
    """The seller as the public sees them: never the email address."""

    id = serializers.IntegerField(read_only=True)
    nickname = serializers.CharField(source="display_name", read_only=True)


class ListingDetailSerializer(serializers.ModelSerializer):
    category = serializers.IntegerField(source="category_id", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    images = ListingImageSerializer(many=True, read_only=True)
    seller = SellerSerializer(read_only=True)
    rejection_reason = serializers.SerializerMethodField()
    is_favorite = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = [
            "id",
            "title",
            "description",
            "price_cents",
            "category",
            "category_name",
            "condition",
            "images",
            "seller",
            "sale_status",
            "moderation_status",
            "rejection_reason",
            "created_at",
            "is_favorite",
        ]
        read_only_fields = fields

    def get_rejection_reason(self, obj: Listing) -> str | None:
        """Owner or staff only; ``None`` for everyone else.

        Returning ``None`` rather than omitting the key keeps the response
        shape stable for the client while still not leaking the operator's
        note to a stranger (contract: "Rejection reason only owner/staff").
        """
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        if user.is_staff or obj.seller_id == user.pk:
            return obj.rejection_reason
        return None

    def get_is_favorite(self, obj: Listing) -> bool:
        # ``list``/``retrieve`` annotate this; a freshly created object has no
        # annotation and simply is not favourited yet.
        return bool(getattr(obj, "is_favorite", False))


class ListingWriteSerializer(serializers.Serializer):
    """Input for create and edit.

    ``images`` is a list of upload ids in display order. Omitting it on an
    edit means "leave the images alone"; sending ``[]`` means "remove them
    all", which the submit step will then refuse as incomplete.
    """

    title = serializers.CharField(max_length=120)
    description = serializers.CharField()
    price_cents = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.filter(is_active=True),
    )
    condition = serializers.ChoiceField(choices=ListingCondition.choices)
    images = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=None,
        allow_empty=True,
        max_length=9,
    )

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A title is required.")
        return value

    def validate_description(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A description is required.")
        return value


class ListingListQuerySerializer(serializers.Serializer):
    """Query-string validation for the browse endpoint.

    ``sort`` is a closed set here rather than being spliced into ``order_by``:
    an unknown value must be a 400, not a 500 from an invalid field name, and
    must never be a way to order by a column the endpoint does not expose.
    """

    SORT_NEWEST = "newest"
    SORT_PRICE_ASC = "price_asc"
    SORT_PRICE_DESC = "price_desc"

    SORT_CHOICES = [SORT_NEWEST, SORT_PRICE_ASC, SORT_PRICE_DESC]

    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    category = serializers.IntegerField(required=False, min_value=1)
    seller = serializers.IntegerField(required=False, min_value=1)
    sort = serializers.ChoiceField(choices=SORT_CHOICES, required=False)
