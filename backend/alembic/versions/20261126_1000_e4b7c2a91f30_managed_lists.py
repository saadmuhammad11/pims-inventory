"""managed lists (item names, manufacturers, suppliers, funding sources,
hospital components) and departments.hospital_component

Revision ID: e4b7c2a91f30
Revises: c253165115f4
Create Date: 2026-11-26 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4b7c2a91f30"
down_revision: str | Sequence[str] | None = "c253165115f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "list_values",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("aliases", sa.Text(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], name=op.f("fk_list_values_category_id_categories")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_list_values")),
        sa.CheckConstraint(
            "kind IN ('item_name', 'manufacturer', 'supplier', 'funding_source', "
            "'hospital_component')",
            name=op.f("ck_list_values_kind"),
        ),
    )
    op.create_index(
        op.f("ix_list_values_category_id"), "list_values", ["category_id"], unique=False
    )
    op.create_index(
        "uq_list_values_kind_value",
        "list_values",
        ["kind", sa.literal_column("lower(value)")],
        unique=True,
    )
    op.add_column("departments", sa.Column("hospital_component", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("departments", "hospital_component")
    op.drop_index("uq_list_values_kind_value", table_name="list_values")
    op.drop_index(op.f("ix_list_values_category_id"), table_name="list_values")
    op.drop_table("list_values")
