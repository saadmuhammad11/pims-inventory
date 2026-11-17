"""item manufacture date

Revision ID: c2e7b4a9d315
Revises: a8d3f5b1c902
Create Date: 2026-11-17 13:00:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2e7b4a9d315"
down_revision: str | None = "a8d3f5b1c902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("items", sa.Column("manufacture_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("items", "manufacture_date")
