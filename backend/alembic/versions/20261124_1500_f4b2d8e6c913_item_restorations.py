"""item_restorations

Revision ID: f4b2d8e6c913
Revises: e3a9c1f7b284
Create Date: 2026-11-24 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4b2d8e6c913"
down_revision: str | None = "e3a9c1f7b284"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "item_restorations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("restored_by_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "restored_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_item_restorations_item_id_items")
        ),
        sa.ForeignKeyConstraint(
            ["restored_by_id"],
            ["users.id"],
            name=op.f("fk_item_restorations_restored_by_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_restorations")),
    )
    op.create_index(
        op.f("ix_item_restorations_item_id"), "item_restorations", ["item_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_item_restorations_item_id"), table_name="item_restorations")
    op.drop_table("item_restorations")
