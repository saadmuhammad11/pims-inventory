from pydantic import BaseModel, ConfigDict


class PersonBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str


class Page[T](BaseModel):
    """Envelope for every list endpoint that can grow."""

    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorResponse(BaseModel):
    """Every error has this shape. `detail` is a sentence fit to show the
    user - except for 422, where it is a list: see ValidationErrorResponse."""

    model_config = ConfigDict(json_schema_extra={"example": {"detail": "Item not found"}})

    detail: str


class FieldError(BaseModel):
    # Where the problem is, e.g. ["body", "custom_fields", "ram"] or ["query", "limit"].
    loc: list[str | int]
    msg: str
    type: str


class ValidationErrorResponse(BaseModel):
    """422: one entry per invalid field. The last element of `loc` is the
    field name; show `msg` beside that field."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "detail": [
                    {
                        "loc": ["body", "custom_fields", "ram"],
                        "msg": "Must be a number",
                        "type": "value_error",
                    }
                ]
            }
        }
    )

    detail: list[FieldError]
