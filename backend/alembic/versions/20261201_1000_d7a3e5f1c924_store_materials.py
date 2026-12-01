"""store catalogue: the materials each store keeps

One row per material per store (a department): consumables, spare parts,
stationery, as the hospital's SAP material-master sheets list them. Not
assets - no asset id, no quantity. Retired with is_active, never deleted;
audited like every other record.

Revision ID: d7a3e5f1c924
Revises: c4e9a2f6b813
Create Date: 2026-12-01 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a3e5f1c924"
down_revision: str | Sequence[str] | None = "c4e9a2f6b813"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "store_materials",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=True),
        sa.Column("material_type", sa.Text(), nullable=True),
        sa.Column("material_group", sa.Text(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("price_control", sa.String(length=32), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by_id", sa.BigInteger(), nullable=True),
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
            ["department_id"],
            ["departments.id"],
            name=op.f("fk_store_materials_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_store_materials_created_by_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_store_materials")),
        sa.CheckConstraint(
            "price_control IN ('moving_average', 'standard')",
            name=op.f("ck_store_materials_price_control"),
        ),
    )
    op.create_index(
        op.f("ix_store_materials_department_id"),
        "store_materials",
        ["department_id"],
        unique=False,
    )
    op.create_index(
        "uq_store_materials_department_name",
        "store_materials",
        ["department_id", sa.literal_column("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_store_materials_department_name", table_name="store_materials")
    op.drop_index(op.f("ix_store_materials_department_id"), table_name="store_materials")
    op.drop_table("store_materials")
