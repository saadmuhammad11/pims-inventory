"""stores belong to a department; locations carry their unit

The hospital, 2026-12-02: only six departments. The wards and units that were
departments become a `unit` on their locations, and the stores become rows of
`stores`, each belonging to a department. This migration only changes the
shape: one store per department that has store materials today (same code and
name), and every material moved to its store. Moving data into the six
departments is app.scripts.merge_departments (audited, through the ORM).

Revision ID: e5b2c8d4a613
Revises: d7a3e5f1c924
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b2c8d4a613"
down_revision: str | Sequence[str] | None = "d7a3e5f1c924"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- locations.unit ---------------------------------------------------------------
    op.add_column("locations", sa.Column("unit", sa.Text(), nullable=True))
    op.drop_constraint("uq_locations_department_block_floor_room", "locations", type_="unique")
    op.create_unique_constraint(
        "uq_locations_department_block_unit_floor_room",
        "locations",
        ["department_id", "block", "unit", "floor", "room"],
        postgresql_nulls_not_distinct=True,
    )

    # --- stores -------------------------------------------------------------------------
    op.create_table(
        "stores",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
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
            ["department_id"], ["departments.id"], name=op.f("fk_stores_department_id_departments")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stores")),
        sa.UniqueConstraint("code", name=op.f("uq_stores_code")),
        sa.UniqueConstraint("name", name=op.f("uq_stores_name")),
    )
    op.create_index(op.f("ix_stores_department_id"), "stores", ["department_id"], unique=False)
    op.execute(
        """
        INSERT INTO stores (department_id, code, name, is_active)
        SELECT d.id, d.code, d.name, true
        FROM departments d
        WHERE EXISTS (SELECT 1 FROM store_materials m WHERE m.department_id = d.id)
        ORDER BY d.code
        """
    )
    op.add_column("store_materials", sa.Column("store_id", sa.BigInteger(), nullable=True))
    op.execute(
        "UPDATE store_materials m SET store_id = s.id FROM stores s"
        " WHERE s.department_id = m.department_id"
    )
    op.alter_column("store_materials", "store_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_store_materials_store_id_stores"),
        "store_materials",
        "stores",
        ["store_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_store_materials_store_id"), "store_materials", ["store_id"], unique=False
    )
    op.drop_index("uq_store_materials_department_name", table_name="store_materials")
    op.create_index(
        "uq_store_materials_store_name",
        "store_materials",
        ["store_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.drop_index(op.f("ix_store_materials_department_id"), table_name="store_materials")
    op.drop_constraint(
        op.f("fk_store_materials_department_id_departments"), "store_materials", type_="foreignkey"
    )
    op.drop_column("store_materials", "department_id")


def downgrade() -> None:
    op.add_column("store_materials", sa.Column("department_id", sa.BigInteger(), nullable=True))
    op.execute(
        "UPDATE store_materials m SET department_id = s.department_id FROM stores s"
        " WHERE s.id = m.store_id"
    )
    op.alter_column("store_materials", "department_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_store_materials_department_id_departments"),
        "store_materials",
        "departments",
        ["department_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_store_materials_department_id"),
        "store_materials",
        ["department_id"],
        unique=False,
    )
    op.drop_index("uq_store_materials_store_name", table_name="store_materials")
    # Fails if two stores of one department share a material name: nothing is merged.
    op.create_index(
        "uq_store_materials_department_name",
        "store_materials",
        ["department_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.drop_index(op.f("ix_store_materials_store_id"), table_name="store_materials")
    op.drop_constraint(
        op.f("fk_store_materials_store_id_stores"), "store_materials", type_="foreignkey"
    )
    op.drop_column("store_materials", "store_id")
    op.drop_index(op.f("ix_stores_department_id"), table_name="stores")
    op.drop_table("stores")

    # Fails if two units of one department share block, floor and room.
    op.drop_constraint("uq_locations_department_block_unit_floor_room", "locations", type_="unique")
    op.create_unique_constraint(
        "uq_locations_department_block_floor_room",
        "locations",
        ["department_id", "block", "floor", "room"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_column("locations", "unit")
