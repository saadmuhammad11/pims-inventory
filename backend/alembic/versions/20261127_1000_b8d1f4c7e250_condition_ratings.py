"""category experts and condition ratings

Revision ID: b8d1f4c7e250
Revises: e4b7c2a91f30
Create Date: 2026-11-27 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d1f4c7e250"
down_revision: str | Sequence[str] | None = "e4b7c2a91f30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


KINDS_BEFORE = (
    "'test', 'alerts', 'area_check', 'area_issue', 'backup', 'problem_report', 'maintenance', "
    "'contract', 'ticket'"
)
KINDS_AFTER = KINDS_BEFORE + ", 'condition_rating'"


def _timestamp(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}")
    )


def upgrade() -> None:
    op.create_table(
        "category_experts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("assigned_by_id", sa.BigInteger(), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by_id", sa.BigInteger(), nullable=True),
        _timestamp("created_at"),
        _fk("category_experts", "assigned_by_id", "users"),
        _fk("category_experts", "category_id", "categories"),
        _fk("category_experts", "removed_by_id", "users"),
        _fk("category_experts", "user_id", "users"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_experts")),
    )
    op.create_index(
        op.f("ix_category_experts_category_id"), "category_experts", ["category_id"], unique=False
    )
    op.create_index(
        op.f("ix_category_experts_user_id"), "category_experts", ["user_id"], unique=False
    )
    op.create_index(
        "uq_category_experts_current",
        "category_experts",
        ["user_id", "category_id"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )

    op.create_table(
        "condition_ratings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("category_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("requested_by_id", sa.BigInteger(), nullable=True),
        sa.Column("previous_rating", sa.SmallInteger(), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("rated_by_id", sa.BigInteger(), nullable=True),
        sa.Column("rated_at", sa.DateTime(timezone=True), nullable=True),
        _timestamp("updated_at"),
        _timestamp("created_at"),
        sa.CheckConstraint(
            "rating BETWEEN 1 AND 10", name=op.f("ck_condition_ratings_rating_range")
        ),
        sa.CheckConstraint(
            "(status = 'rated') = (rating IS NOT NULL AND rated_by_id IS NOT NULL "
            "AND rated_at IS NOT NULL)",
            name=op.f("ck_condition_ratings_rated_has_rating"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'rated')", name=op.f("ck_condition_ratings_status")
        ),
        _fk("condition_ratings", "category_id", "categories"),
        _fk("condition_ratings", "item_id", "items"),
        _fk("condition_ratings", "rated_by_id", "users"),
        _fk("condition_ratings", "requested_by_id", "users"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_condition_ratings")),
    )
    op.create_index(
        op.f("ix_condition_ratings_category_id"), "condition_ratings", ["category_id"], unique=False
    )
    op.create_index(
        op.f("ix_condition_ratings_item_id"), "condition_ratings", ["item_id"], unique=False
    )
    op.create_index(
        op.f("ix_condition_ratings_rated_by_id"), "condition_ratings", ["rated_by_id"], unique=False
    )
    op.create_index(
        "ix_condition_ratings_status_created_at",
        "condition_ratings",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_condition_ratings_one_pending",
        "condition_ratings",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    # The existing inventory: every item in service with no rating yet waits
    # for its category's experts, so they can work through the backlog.
    op.execute(
        """
        INSERT INTO condition_ratings (item_id, category_id, status, requested_by_id)
        SELECT id, category_id, 'pending', created_by_id FROM items
        WHERE condition_rating IS NULL AND deleted_at IS NULL AND status <> 'disposed'
        """
    )

    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind "
        f"CHECK (kind IN ({KINDS_AFTER}))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE kind = 'condition_rating'")
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_kind")
    op.execute(
        f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_kind "
        f"CHECK (kind IN ({KINDS_BEFORE}))"
    )
    op.drop_index("uq_condition_ratings_one_pending", table_name="condition_ratings")
    op.drop_index("ix_condition_ratings_status_created_at", table_name="condition_ratings")
    op.drop_index(op.f("ix_condition_ratings_rated_by_id"), table_name="condition_ratings")
    op.drop_index(op.f("ix_condition_ratings_item_id"), table_name="condition_ratings")
    op.drop_index(op.f("ix_condition_ratings_category_id"), table_name="condition_ratings")
    op.drop_table("condition_ratings")
    op.drop_index("uq_category_experts_current", table_name="category_experts")
    op.drop_index(op.f("ix_category_experts_user_id"), table_name="category_experts")
    op.drop_index(op.f("ix_category_experts_category_id"), table_name="category_experts")
    op.drop_table("category_experts")
