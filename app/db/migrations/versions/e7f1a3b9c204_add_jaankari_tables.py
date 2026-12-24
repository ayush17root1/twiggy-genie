"""Add nutrition_items, meal_logs, and surprise_shown_dishes tables for Genie Se Jaankari."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7f1a3b9c204"
down_revision: str | None = "c4d8e2f1a903"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "nutrition_items",
        sa.Column("slug", sa.String(length=80), primary_key=True),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("serving_unit", sa.String(length=40), nullable=False),
        sa.Column("serving_grams", sa.Float(), nullable=True),
        sa.Column("calories_kcal", sa.Float(), nullable=True),
        sa.Column("protein_g", sa.Float(), nullable=True),
        sa.Column("carbs_g", sa.Float(), nullable=True),
        sa.Column("sugar_g", sa.Float(), nullable=True),
        sa.Column("fat_g", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("is_menu_base", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("aliases", sa.JSON(), nullable=False),
    )
    op.create_index("ix_nutrition_items_display_name", "nutrition_items", ["display_name"])

    op.create_table(
        "meal_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("chat_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "food_slug",
            sa.String(length=80),
            sa.ForeignKey("nutrition_items.slug", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("food_name", sa.String(length=160), nullable=False),
        sa.Column("meal_slot", sa.String(length=20), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("calories_kcal", sa.Float(), nullable=True),
        sa.Column("protein_g", sa.Float(), nullable=True),
        sa.Column("carbs_g", sa.Float(), nullable=True),
        sa.Column("sugar_g", sa.Float(), nullable=True),
        sa.Column("fat_g", sa.Float(), nullable=True),
        sa.Column("nutrition_source", sa.String(length=120), nullable=False),
        sa.Column("log_date", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name="pos_meal_quantity"),
        sa.CheckConstraint(
            "meal_slot IN ('breakfast', 'lunch', 'dinner', 'snack')",
            name="valid_meal_slot",
        ),
    )
    op.create_index("ix_meal_logs_user_id", "meal_logs", ["user_id"])
    op.create_index("ix_meal_logs_log_date", "meal_logs", ["log_date"])

    op.create_table(
        "surprise_shown_dishes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dish_id",
            sa.String(length=16),
            sa.ForeignKey("dishes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "dish_id", name="uq_surprise_session_dish"),
    )
    op.create_index("ix_surprise_shown_dishes_session_id", "surprise_shown_dishes", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_surprise_shown_dishes_session_id", table_name="surprise_shown_dishes")
    op.drop_table("surprise_shown_dishes")
    op.drop_index("ix_meal_logs_log_date", table_name="meal_logs")
    op.drop_index("ix_meal_logs_user_id", table_name="meal_logs")
    op.drop_table("meal_logs")
    op.drop_index("ix_nutrition_items_display_name", table_name="nutrition_items")
    op.drop_table("nutrition_items")
