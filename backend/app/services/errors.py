"""Exceptions raised by services. Endpoints translate them with
`app.api.deps.run_service`; services never import FastAPI."""

from typing import Any


class ValidationFailed(Exception):
    """Becomes a 422. Carries FastAPI-style error dicts (see field_error)."""

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        super().__init__("validation failed")
        self.errors = errors


class Forbidden(Exception):
    """Becomes a 403."""


class Conflict(Exception):
    """Becomes a 409: the request is valid but the record's state forbids it."""


class NotFound(Exception):
    """Becomes a 404: the record is not (or no longer) one this user may see."""
