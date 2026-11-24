from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.core.config import get_settings

# In development short passwords are allowed (the owner runs every account on
# "1234" while the system is being built); anywhere else the minimum is 8.
DEV_PASSWORD_MIN_LENGTH = 4
PASSWORD_MIN_LENGTH = 8


def password_min_length() -> int:
    if get_settings().app_env == "development":
        return DEV_PASSWORD_MIN_LENGTH
    return PASSWORD_MIN_LENGTH


def _long_enough(value: str) -> str:
    minimum = password_min_length()
    if len(value) < minimum:
        raise ValueError(f"String should have at least {minimum} characters")
    return value


Password = Annotated[str, StringConstraints(max_length=128), AfterValidator(_long_enough)]


# Bounded so that nobody can make the server hash a megabyte of "password".
LoginText = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Token = Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class LoginRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"username": "staff1", "password": "correct-horse-battery"}}
    )

    username: LoginText
    password: LoginText


class TokenPair(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIs...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
                "token_type": "bearer",
                "expires_in": 900,
            }
        }
    )

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # access token lifetime, seconds


class RefreshRequest(BaseModel):
    refresh_token: Token


class ChangePasswordRequest(BaseModel):
    current_password: LoginText
    new_password: Password
