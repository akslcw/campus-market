from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins
from rest_framework import status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from campus_market_api.core.errors import DomainError
from campus_market_api.core.permissions import IsVerifiedActiveUser
from campus_market_api.uploads.models import Upload
from campus_market_api.uploads.policies import can_read_upload
from campus_market_api.uploads.services import UploadRejected
from campus_market_api.uploads.services import create_upload
from campus_market_api.uploads.storage import get_private_storage

from .serializers import UploadCreateSerializer
from .serializers import UploadSerializer


class UploadRejectedError(DomainError):
    """A rejected upload is a client error, not a server error.

    Subclasses ``DomainError`` so the reason - ``upload_too_large``,
    ``unsupported_image``, ``corrupt_image``, ``image_too_large`` - reaches the
    client as ``code``. The client has to distinguish them without parsing the
    message: the first calls for a smaller file, the second for a different
    format, and the third means the file is damaged.
    """

    status_code = status.HTTP_400_BAD_REQUEST


class UploadViewSet(
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Create uploads and read them back through an authorised endpoint.

    There is no ``list``: uploads belong to a person, and an endpoint that
    enumerates them would be a way to discover other people's unbound files.
    """

    serializer_class = UploadSerializer
    queryset = Upload.objects.all()
    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self):
        if self.action == "create":
            return [IsVerifiedActiveUser()]
        if self.action == "content":
            # Deliberately not ``IsAuthenticated``. If the framework answered
            # first, an anonymous prober would get a 403 for every id while a
            # signed-in stranger got a 404 for one - a difference that reveals
            # which ids exist. Letting the view answer instead gives every
            # caller exactly one rule: unreadable is 404.
            return [AllowAny()]
        return super().get_permissions()

    def get_queryset(self):
        # ``retrieve`` is metadata for the uploader only. Anything wider goes
        # through the content endpoint, which applies the per-kind policy.
        return Upload.objects.filter(owner=self.request.user)

    @extend_schema(
        request=UploadCreateSerializer,
        responses={201: UploadSerializer},
        description=(
            "Upload one image. The server decodes the bytes, rejects anything "
            "that is not a JPEG/PNG/WebP image, re-encodes it (dropping EXIF "
            "and other metadata) and stores it outside any public path. The "
            "returned id is what listing and message payloads refer to."
        ),
    )
    def create(self, request, *args, **kwargs):
        payload = UploadCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        try:
            upload = create_upload(
                owner=request.user,
                kind=payload.validated_data["kind"],
                uploaded_file=payload.validated_data["file"],
            )
        except UploadRejected as exc:
            raise UploadRejectedError(
                detail=str(exc.detail),
                code=getattr(exc, "code", "invalid_upload"),
            ) from exc

        return Response(
            UploadSerializer(upload).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        responses={200: bytes},
        description=(
            "Read the bytes of one upload. Authorisation is resolved server "
            "side and an unauthorised id is indistinguishable from a missing "
            "one."
        ),
    )
    @action(detail=True, methods=["get"], url_path="content")
    def content(self, request, pk=None):
        try:
            upload = Upload.objects.get(pk=pk)
        except (Upload.DoesNotExist, ValueError, DjangoValidationError) as exc:
            # A non-UUID ``pk`` raises Django's ValidationError, not ValueError
            # - it comes back from the field's ``to_python``. Catching only
            # ValueError turned a malformed id into a 500, which is both a
            # wrong answer and a way to tell real ids from junk ones.
            raise Http404 from exc

        if not can_read_upload(upload, request.user):
            # Same response as a missing id, on purpose.
            raise Http404

        storage = get_private_storage()
        try:
            handle = storage.open(upload.storage_key, "rb")
        except FileNotFoundError as exc:
            # A row whose file is gone is a server-side inconsistency; report
            # it as missing rather than as a 500 so one bad row does not take
            # an endpoint down, but it must be visible in logs.
            raise Http404 from exc

        response = FileResponse(handle, content_type=upload.mime)
        response["Content-Length"] = str(upload.bytes)
        # The client supplies nothing that reaches these headers: the content
        # type comes from the server's own decode, and the file name is the
        # upload id, never the original upload name (which would be both an
        # information leak and a header-injection surface).
        response["Content-Disposition"] = f'inline; filename="{upload.pk}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, max-age=300"
        return response
