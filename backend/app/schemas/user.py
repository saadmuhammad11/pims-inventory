from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.permissions import Permission
from app.models.enums import Role
from app.schemas.auth import Password

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=50,
        pattern=r"^[A-Za-z0-9._-]+$",
    ),
]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]


class DepartmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    # The hospital it belongs to (Islamabad Hospital, Children Hospital, ...).
    hospital_component: str | None = None
    is_active: bool


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    username: str
    email: str | None
    role: Role
    department: DepartmentRead | None
    is_active: bool
    # Who deactivated it (null while active, or if not recorded). A manager
    # may reactivate only accounts they deactivated themselves.
    deactivated_by_id: int | None = None
    created_at: datetime
    # True = this person must choose a new password before anything else:
    # every other request is answered 403 until they have (see /auth/me).
    must_change_password: bool = False
    # Area checks: where the person normally works, whether they are excused
    # (always, or until a date - leave), and the shifts they work (null = all).
    location_id: int | None = None
    area_check_exempt: bool = False
    area_check_exempt_until: date | None = None
    area_check_shift_ids: list[int] | None = None


class CurrentUserRead(UserRead):
    # Clients decide what to show from this list, not from the role name.
    permissions: list[Permission]
    # Category expert: the categories whose items' condition this person rates.
    expert_category_ids: list[int] = []


class UserCreate(BaseModel):
    full_name: Name
    username: Username
    email: Email | None = None
    password: Password
    role: Role = Role.STAFF
    department_id: int | None = None
    # Category expert (administrators only; managers only): the categories
    # whose items' condition this person will rate, in every department.
    expert_category_ids: list[int] | None = None


class UserUpdate(BaseModel):
    """Partial update: only fields present in the request body are changed."""

    full_name: Name | None = None
    email: Email | None = None
    role: Role | None = None
    department_id: int | None = None
    is_active: bool | None = None
    # Area checks (administrators only): see UserRead.
    location_id: int | None = None
    area_check_exempt: bool | None = None
    area_check_exempt_until: date | None = None
    area_check_shift_ids: list[int] | None = None
    # Category expert (administrators only): replaces the person's expert
    # categories with exactly these ([] = no longer an expert). Managers
    # only: changing a manager's role to anything else ends them.
    expert_category_ids: list[int] | None = None


class PasswordReset(BaseModel):
    new_password: Password
