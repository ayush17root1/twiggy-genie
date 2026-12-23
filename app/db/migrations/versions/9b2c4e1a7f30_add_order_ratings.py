"""Add personal order rating columns (Taste Memory)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b2c4e1a7f30"
down_revision: str | None = "669c413d8f06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("user_rating", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("user_note", sa.String(length=280), nullable=True))
        batch_op.add_column(sa.Column("rated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_check_constraint(
            "valid_user_rating",
            "user_rating IS NULL OR (user_rating >= 1 AND user_rating <= 5)",
        )


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("valid_user_rating", type_="check")
        batch_op.drop_column("rated_at")
        batch_op.drop_column("user_note")
        batch_op.drop_column("user_rating")
