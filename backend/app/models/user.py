from datetime import datetime

from sqlalchemy import ForeignKey, Index, func, text, true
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
