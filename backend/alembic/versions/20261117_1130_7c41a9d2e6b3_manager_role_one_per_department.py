"""manager role, one per department

Revision ID: 7c41a9d2e6b3
Revises: 1720de5ecdae
Create Date: 2026-11-17 11:30:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c41a9d2e6b3"
down_revision: str | None = "1720de5ecdae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # users.role is TEXT with a CHECK: allow the new value.
    op.execute("ALTER TABLE users DROP CONSTRAINT ck_users_role")
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT ck_users_role "
        "CHECK (role IN ('admin', 'manager', 'staff'))"
    )
    op.create_index(
        "uq_users_one_manager_per_department",
        "users",
        ["department_id"],
        unique=True,
        postgresql_where=sa.text("role = 'manager' AND is_active"),
    )


def downgrade() -> None:
    op.drop_index("uq_users_one_manager_per_department", table_name="users")
    # Managers become staff: the old constraint has no place for them.
    op.execute("UPDATE users SET role = 'staff' WHERE role = 'manager'")
    op.execute("ALTER TABLE users DROP CONSTRAINT ck_users_role")
    op.execute("ALTER TABLE users ADD CONSTRAINT ck_users_role CHECK (role IN ('admin', 'staff'))")
