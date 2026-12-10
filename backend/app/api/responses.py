"""OpenAPI documentation for error statuses beyond the common ones.

Every operation already documents 401/403/404/409/422 (`ERROR_RESPONSES` in
main.py). A route that can answer anything else says so with `errors(...)`,
so generated clients (the mobile app) know the status exists:

    @router.post("/x", responses=errors({400: "Why it happens"}))
"""

from typing import Any

from app.schemas.common import ErrorResponse


def errors(descriptions: dict[int, str]) -> dict[int | str, dict[str, Any]]:
    return {
        code: {"model": ErrorResponse, "description": text} for code, text in descriptions.items()
    }
