"""downtime and replacement planning fields

categories: is_critical, useful_life_years, replacement_cost.
repair_logs: vendor, vendor_called_on, vendor_attended_on.

Revision ID: e3a9c1f7b284
Revises: d1f8a3b5c602
Create Date: 2026-11-24 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3a9c1f7b284"
down_revision: str | None = "d1f8a3b5c602"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "categories",
        sa.Column("is_critical", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("categories", sa.Column("useful_life_years", sa.SmallInteger(), nullable=True))
    op.add_column("categories", sa.Column("replacement_cost", sa.Numeric(14, 2), nullable=True))
    op.create_check_constraint(
        op.f("ck_categories_useful_life_years_range"),
        "categories",
        "useful_life_years BETWEEN 1 AND 50",
    )
    op.create_check_constraint(
        op.f("ck_categories_replacement_cost_non_negative"),
        "categories",
        "replacement_cost >= 0",
    )
    op.add_column("repair_logs", sa.Column("vendor", sa.Text(), nullable=True))
    op.add_column("repair_logs", sa.Column("vendor_called_on", sa.Date(), nullable=True))
    op.add_column("repair_logs", sa.Column("vendor_attended_on", sa.Date(), nullable=True))
    op.create_check_constraint(
        op.f("ck_repair_logs_vendor_attended_after_called"),
        "repair_logs",
        "vendor_attended_on >= vendor_called_on",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_repair_logs_vendor_attended_after_called"), "repair_logs", type_="check"
    )
    op.drop_column("repair_logs", "vendor_attended_on")
    op.drop_column("repair_logs", "vendor_called_on")
    op.drop_column("repair_logs", "vendor")
    op.drop_constraint(
        op.f("ck_categories_replacement_cost_non_negative"), "categories", type_="check"
    )
    op.drop_constraint(op.f("ck_categories_useful_life_years_range"), "categories", type_="check")
    op.drop_column("categories", "replacement_cost")
    op.drop_column("categories", "useful_life_years")
    op.drop_column("categories", "is_critical")
