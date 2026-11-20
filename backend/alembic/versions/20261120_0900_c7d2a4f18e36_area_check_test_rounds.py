"""area check test rounds

Revision ID: c7d2a4f18e36
Revises: e43c75a431d1
Create Date: 2026-11-20 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7d2a4f18e36"
down_revision: str | None = "e43c75a431d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A round an administrator starts by hand to try the flow: it belongs to
    # no shift, and is left out of the compliance figures.
    op.add_column(
        "area_check_rounds",
        sa.Column("is_test", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.alter_column("area_check_rounds", "shift_id", existing_type=sa.BigInteger(), nullable=True)


def downgrade() -> None:
    # Test rounds cannot exist without the column. Rows that point at them are
    # detached first; the checks people sent stay.
    op.execute(
        "UPDATE area_check_submissions SET round_id = NULL WHERE round_id IN "
        "(SELECT id FROM area_check_rounds WHERE is_test)"
    )
    op.execute(
        "UPDATE area_check_flags SET round_id = NULL WHERE round_id IN "
        "(SELECT id FROM area_check_rounds WHERE is_test)"
    )
    op.execute(
        "DELETE FROM area_check_assignments WHERE round_id IN "
        "(SELECT id FROM area_check_rounds WHERE is_test)"
    )
    op.execute("DELETE FROM area_check_rounds WHERE is_test")
    op.alter_column("area_check_rounds", "shift_id", existing_type=sa.BigInteger(), nullable=False)
    op.drop_column("area_check_rounds", "is_test")
