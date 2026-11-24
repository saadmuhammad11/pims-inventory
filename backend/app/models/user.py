from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, false, func, text, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, intpk
from app.models.enums import Role, str_enum
from app.models.org import Department


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[intpk]
    full_name: Mapped[str]
    username: Mapped[str]  # always stored lowercase
    email: Mapped[str | None]
    password_hash: Mapped[str]
    role: Mapped[Role] = mapped_column(str_enum(Role, "role"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    is_active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    # Who deactivated the account (cleared on reactivation). A manager may
    # reactivate only an account they deactivated themselves; NULL (or anyone
    # else) = administrators only.
    deactivated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Signed in with a default or weak password in production, or had it set
    # by somebody else: nothing works until they choose their own.
    must_change_password: Mapped[bool] = mapped_column(server_default=false(), default=False)
    # When the password last changed. Access tokens issued before it are refused.
    password_changed_at: Mapped[datetime | None]

    # --- area checks ---
    # Where this person normally works: the place an area check starts from.
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    # Not asked for area checks at all ...
    area_check_exempt: Mapped[bool] = mapped_column(server_default=false(), default=False)
    # ... or not until this day has passed (leave). The last day off, inclusive.
    area_check_exempt_until: Mapped[date | None]
    # The shifts (area_check_shifts.id) this person works. NULL = every shift.
    area_check_shift_ids: Mapped[list[int] | None] = mapped_column(JSONB(none_as_null=True))

    department: Mapped[Department | None] = relationship()


Index("uq_users_username_lower", func.lower(User.username), unique=True)
Index("uq_users_email_lower", func.lower(User.email), unique=True)
# A department has at most one (active) manager.
Index(
    "uq_users_one_manager_per_department",
    User.department_id,
    unique=True,
    postgresql_where=text("role = 'manager' AND is_active"),
)


class RefreshToken(CreatedAtMixin, Base):
    """One row per issued refresh token, so tokens can be revoked server-side."""

    __tablename__ = "refresh_tokens"

    id: Mapped[intpk]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    jti: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    user_agent: Mapped[str | None]
