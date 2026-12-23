"""Add safe group orders and per-participant items tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d8e2f1a903"
down_revision: str | None = "9b2c4e1a7f30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "host_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("city", sa.String(length=64), nullable=False),
        sa.Column(
            "restaurant_id",
            sa.String(length=16),
            sa.ForeignKey("restaurants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED', 'ORDERED')", name="valid_group_status"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_group_orders_host_user_id", "group_orders", ["host_user_id"])
    op.create_index("ix_group_orders_token_hash", "group_orders", ["token_hash"])

    op.create_table(
        "group_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "group_id",
            sa.String(length=36),
            sa.ForeignKey("group_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("participant_name", sa.String(length=60), nullable=False),
        sa.Column("participant_diet", sa.String(length=20), nullable=False),
        sa.Column("participant_allergens", sa.JSON(), nullable=False),
        sa.Column("dish_id", sa.String(length=16), sa.ForeignKey("dishes.id"), nullable=False),
        sa.Column("dish_name", sa.String(length=200), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name="pos_group_qty"),
        sa.CheckConstraint("unit_price >= 0", name="nonneg_group_unit_price"),
        sa.CheckConstraint(
            "participant_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="valid_participant_diet",
        ),
    )
    op.create_index("ix_group_items_group_id", "group_items", ["group_id"])


def downgrade() -> None:
    op.drop_index("ix_group_items_group_id", table_name="group_items")
    op.drop_table("group_items")
    op.drop_index("ix_group_orders_token_hash", table_name="group_orders")
    op.drop_index("ix_group_orders_host_user_id", table_name="group_orders")
    op.drop_table("group_orders")
