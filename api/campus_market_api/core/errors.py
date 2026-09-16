"""Uniform error envelope for the business API.

The contract fixes business API errors as ``{code, detail, fields?}``. DRF's
default shape is different (``{"field": ["msg"]}`` with no stable code), so the
envelope is normalised here, once, rather than in every view.

Only errors DRF already turned into a ``Response`` are rewritten. Anything
unhandled returns ``None``, which lets Django produce its normal 500 response
instead of disguising a server bug as a client error.

Note that django-allauth's headless endpoints do NOT go through this handler:
they return allauth's own ``errors[]/flows/meta`` payload. That separation is
intentional and mirrors the front end's API adapter, which keeps allauth
flow errors apart from business errors.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions as drf_exceptions
from rest_framework.views import exception_handler as drf_exception_handler

if TYPE_CHECKING:
    # ``Response`` appears only in this module's annotations, and every module
    # that imports the handler would otherwise drag rest_framework's response
    # machinery in behind it.
    from rest_framework.response import Response


class DomainError(drf_exceptions.APIException):
    """An ``APIException`` whose code survives into the envelope.

    ``APIException`` accepts a ``code`` but only tucks it inside ``detail``,
    where this module cannot read it back reliably (``detail`` may be a string,
    a list or a nested dict). A domain refusal needs the code as a first-class
    field: a client has to tell "your image is too large" apart from "you are
    not the owner" without matching on prose, and both are 400s.

    Subclasses pass their reason to the constructor and it is reported as
    ``code``; the class attribute is the fallback.
    """

    api_code: str | None = None

    def __init__(self, detail=None, code=None) -> None:
        super().__init__(detail=detail, code=code)
        self.api_code = code or self.api_code or self.default_code


# Stable machine-readable codes. The front end switches on these; the HTTP
# status alone is not enough (422 and 400 both mean "invalid input" but a
# caller needs to know whether to highlight fields).
_CODE_BY_EXCEPTION: tuple[tuple[type[BaseException], str], ...] = (
    (drf_exceptions.ValidationError, "validation_error"),
    (drf_exceptions.NotAuthenticated, "not_authenticated"),
    (drf_exceptions.AuthenticationFailed, "authentication_failed"),
    (drf_exceptions.PermissionDenied, "permission_denied"),
    (drf_exceptions.NotFound, "not_found"),
    (drf_exceptions.MethodNotAllowed, "method_not_allowed"),
    (drf_exceptions.NotAcceptable, "not_acceptable"),
    (drf_exceptions.UnsupportedMediaType, "unsupported_media_type"),
    (drf_exceptions.Throttled, "throttled"),
    (drf_exceptions.APIException, "api_error"),
    (Http404, "not_found"),
    (PermissionDenied, "permission_denied"),
)

_DEFAULT_DETAIL: dict[str, str] = {
    "validation_error": "The submitted data is not valid.",
    "not_authenticated": "Authentication is required.",
    "authentication_failed": "The credentials are not valid.",
    "permission_denied": "You do not have permission to perform this action.",
    "not_found": "The requested resource was not found.",
    "method_not_allowed": "This method is not allowed for this resource.",
    "throttled": "Too many requests. Try again later.",
}


# Codes that describe the exception *class* rather than the reason. A
# permission class that declares nothing produces one of these, and it is no
# more informative than the mapping below.
_GENERIC_CODES = frozenset(
    {
        "error",
        "invalid",
        "permission_denied",
        "not_authenticated",
        "authentication_failed",
    },
)

# DRF's ``check_permissions`` passes a permission class's own ``code`` to
# ``PermissionDenied``, but ``APIException`` stores it inside ``detail`` (as an
# ``ErrorDetail``) rather than on the exception. These are the classes it does
# that for; reading it back is what lets a client tell "verify your email"
# apart from "this account is suspended" - both 403s.
_PERMISSION_EXCEPTIONS = (
    drf_exceptions.PermissionDenied,
    drf_exceptions.NotAuthenticated,
    drf_exceptions.AuthenticationFailed,
)


def _code_for(exc: BaseException) -> str:
    # A domain refusal explains itself better than its exception class does, so
    # its own code wins over the generic one below.
    explicit = getattr(exc, "api_code", None)
    if explicit:
        return str(explicit)
    if isinstance(exc, _PERMISSION_EXCEPTIONS):
        declared = getattr(exc.detail, "code", None)
        if declared and declared not in _GENERIC_CODES:
            return str(declared)
    for exc_type, code in _CODE_BY_EXCEPTION:
        if isinstance(exc, exc_type):
            return code
    return "error"


def _flatten(value: Any) -> list[str]:
    """Flatten DRF's arbitrarily nested serializer errors into a list of strings.

    A serializer field can produce ``{"images": {"0": {"file": ["too big"]}}}``.
    Callers want to render a message; walking the structure is this layer's job.
    """
    if isinstance(value, dict):
        messages: list[str] = []
        for nested in value.values():
            messages.extend(_flatten(nested))
        return messages
    if isinstance(value, (list, tuple)):
        messages = []
        for nested in value:
            messages.extend(_flatten(nested))
        return messages
    return [str(value)]


def _detail_for(exc: BaseException, response: Response, code: str) -> str:
    throttle_wait = getattr(exc, "wait", None)
    if code == "throttled" and throttle_wait is not None:
        return f"Too many requests. Try again in {int(throttle_wait)} seconds."
    data = response.data
    if isinstance(data, dict) and "detail" in data:
        nested = data["detail"]
        if not isinstance(nested, (dict, list)):
            return str(nested)
    return _DEFAULT_DETAIL.get(code, "The request could not be completed.")


def _fields_for(response: Response) -> dict[str, list[str]] | None:
    data = response.data
    if not isinstance(data, dict) or "detail" in data:
        return None
    fields = {str(name): _flatten(value) for name, value in data.items()}
    return fields or None


def api_exception_handler(exc: BaseException, context: dict) -> Response | None:
    """DRF ``EXCEPTION_HANDLER`` that emits the contract's error envelope."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    code = _code_for(exc)
    payload: dict[str, Any] = {
        "code": code,
        "detail": _detail_for(exc, response, code),
    }
    fields = _fields_for(response)
    if fields is not None:
        payload["fields"] = fields

    response.data = payload
    return response
