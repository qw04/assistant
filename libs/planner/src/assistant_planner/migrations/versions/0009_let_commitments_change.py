"""Let a commitment be edited, end on a day and skip weeks.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("commitments", sa.Column("last_day", sa.Date(), nullable=True), schema="planner")
    op.create_check_constraint(
        "ck_commitments_last_day_if_repeats",
        "commitments",
        "repeats IS NOT NULL OR last_day IS NULL",
        schema="planner",
    )
    op.add_column(
        "commitments",
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        schema="planner",
    )


def downgrade() -> None:
    op.drop_column("commitments", "edited_at", schema="planner")
    op.drop_constraint(
        "ck_commitments_last_day_if_repeats", "commitments", schema="planner", type_="check"
    )
    op.drop_column("commitments", "last_day", schema="planner")
