"""HTTP-level protection applied to every response and request."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.core.config import get_settings

JSON_BODY_LIMIT = 1024 * 1024  # no JSON request in this API comes near 1 MB
BODY_METHODS = {"POST", "PUT", "PATCH"}
# The only routes that take files. Every other request - whatever its
# Content-Type says - is held to JSON_BODY_LIMIT: FastAPI reads the whole body
# of any request it parses, so a large body with an unusual Content-Type
# (`Application/JSON`, `text/plain`, `x+json`) must not get the upload limit.
UPLOAD_PATHS = frozenset({"/api/v1/photos", "/api/v1/imports", "/api/v1/area-checks/photos"})
# The interactive docs page needs scripts and styles; nothing else does.
DOCS_SUFFIXES = ("/docs", "/redoc", "/docs/oauth2-redirect")


def _too_large(limit_bytes: int) -> JSONResponse:
    megabytes = max(1, limit_bytes // (1024 * 1024))
    return JSONResponse(
        {"detail": f"The request is larger than the {megabytes} MB allowed"}, status_code=413
    )


def _refusal(request: Request) -> JSONResponse | None:
    """A response refusing the request because of its size, or None if it may proceed."""
    if request.method not in BODY_METHODS:
        return None
    settings = get_settings()
    length = request.headers.get("content-length")
    is_upload = request.method == "POST" and request.url.path.rstrip("/") in UPLOAD_PATHS
    limit = settings.request_max_body_mb * 1024 * 1024 if is_upload else JSON_BODY_LIMIT
    if length is None:
        if "chunked" in request.headers.get("transfer-encoding", "").lower():
            # Cannot be bounded up front; no client of this API needs it.
            return JSONResponse(
                {"detail": "Send a Content-Length header (chunked uploads are not accepted)"},
                status_code=411,
            )
        return None
    if not length.isdigit():
        return JSONResponse({"detail": "Invalid Content-Length header"}, status_code=400)
    return _too_large(limit) if int(length) > limit else None


async def http_guard_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Refuses oversized requests before reading them, and puts the security
    headers on every response - the refusals included."""
    response = _refusal(request) or await call_next(request)

    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    # API responses carry tokens and hospital records: never cached unless an
    # endpoint says otherwise (photos and QR images set their own private max-age).
    headers.setdefault("Cache-Control", "no-store")
    if not request.url.path.endswith(DOCS_SUFFIXES):
        headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if get_settings().hsts_enabled:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response
