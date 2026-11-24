"""users.deactivated_by_id

Who deactivated an account, so that a manager can reactivate only the
accounts they deactivated themselves. Existing deactivated accounts get
NULL: administrators only.

Revision ID: c7d2e9a14b36
Revises: b4e1c7d93a20
Create Date: 2026-11-24 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7d2e9a14b36"
down_revision: str | None = "b4e1c7d93a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deactivated_by_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_deactivated_by_id_users"), "users", "users", ["deactivated_by_id"], ["id"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_users_deactivated_by_id_users"), "users", type_="foreignkey")
    op.drop_column("users", "deactivated_by_id")
