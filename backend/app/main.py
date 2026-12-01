from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import DataError

from app import __version__
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.http import http_guard_middleware
from app.core.logging import REQUEST_ID_HEADER, configure_logging, request_logging_middleware
from app.schemas.common import ErrorResponse, ValidationErrorResponse

API_V1_PREFIX = "/api/v1"


# Documented on every operation, so generated clients know the error shapes.
# Which of them an endpoint can actually return follows from what it does.
ERROR_RESPONSES: dict[int | str, dict] = {
    401: {"model": ErrorResponse, "description": "Missing, invalid or expired access token"},
    403: {"model": ErrorResponse, "description": "Signed in, but not allowed to do this"},
    404: {"model": ErrorResponse, "description": "No such record"},
    409: {
        "model": ErrorResponse,
        "description": "Valid request, but the record's current state does not allow it",
    },
    422: {"model": ValidationErrorResponse, "description": "One or more fields are invalid"},
}


def _operation_id(route: APIRoute) -> str:
    # operationId == endpoint function name, so generated API clients (mobile,
    # TypeScript) get readable method names like `getHealth`.
    return route.name


def _is_nul_character(exc: DataError) -> bool:
    """Postgres stores no NUL character in text or JSONB: psycopg refuses one
    in a text value, the server one written as \\u0000 in JSON (22P05)."""
    return getattr(exc.orig, "sqlstate", None) == "22P05" or "NUL (0x00)" in str(exc.orig)


async def _nul_character_handler(request: Request, exc: Exception) -> JSONResponse:
    """A NUL character in submitted text (any field) is the client's error, a
    422 - not a 500. Any other DataError is still a server error."""
    if not isinstance(exc, DataError) or not _is_nul_character(exc):
        raise exc
    return JSONResponse(
        {
            "detail": [
                {
                    "loc": ["body"],
                    "msg": "Text cannot contain the NUL character (\\u0000)",
                    "type": "value_error",
                }
            ]
        },
        status_code=422,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "REST API for the PIMS hospital inventory system. "
            "Serves the web app and the mobile app alike. "
            "See docs/API_GUIDE.md in the repository for the flows step by step."
        ),
        openapi_url=f"{API_V1_PREFIX}/openapi.json",
        docs_url=f"{API_V1_PREFIX}/docs" if settings.api_docs_enabled else None,
        redoc_url=f"{API_V1_PREFIX}/redoc" if settings.api_docs_enabled else None,
        generate_unique_id_function=_operation_id,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, "Retry-After", "Idempotency-Replayed"],
    )
    # Registered last = runs first: every response, errors included, gets the
    # request id and the security headers.
    app.middleware("http")(http_guard_middleware)
    app.middleware("http")(request_logging_middleware)

    app.add_exception_handler(DataError, _nul_character_handler)
    app.include_router(api_router, prefix=API_V1_PREFIX, responses=ERROR_RESPONSES)
    return app
