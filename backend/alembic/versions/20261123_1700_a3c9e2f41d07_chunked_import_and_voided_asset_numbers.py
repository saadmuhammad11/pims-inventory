"""chunked import and voided asset numbers

Revision ID: a3c9e2f41d07
Revises: f7a1d5c83b69
Create Date: 2026-11-23 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a3c9e2f41d07"
down_revision: str | None = "f7a1d5c83b69"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "voided_asset_numbers",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("asset_id", sa.Text(), nullable=False),
        sa.Column("category_code", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("import_batch_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batches.id"],
            name=op.f("fk_voided_asset_numbers_import_batch_id_import_batches"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voided_asset_numbers")),
        sa.UniqueConstraint("asset_id", name=op.f("uq_voided_asset_numbers_asset_id")),
    )
    op.add_column(
        "import_batches",
        sa.Column("import_options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "import_batches",
        sa.Column("asset_numbers_from", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.execute("ALTER TABLE import_batches DROP CONSTRAINT ck_import_batches_status")
    op.execute(
        "ALTER TABLE import_batches ADD CONSTRAINT ck_import_batches_status "
        "CHECK (status IN ('uploaded', 'importing', 'imported'))"
    )


def downgrade() -> None:
    # An import stopped part way cannot be described without the new status:
    # this fails rather than pretend it finished or never started.
    op.execute("ALTER TABLE import_batches DROP CONSTRAINT ck_import_batches_status")
    op.execute(
        "ALTER TABLE import_batches ADD CONSTRAINT ck_import_batches_status "
        "CHECK (status IN ('uploaded', 'imported'))"
    )
    op.drop_column("import_batches", "asset_numbers_from")
    op.drop_column("import_batches", "import_options")
    op.drop_table("voided_asset_numbers")
