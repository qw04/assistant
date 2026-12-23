"""Let a commitment be edited, end on a day and skip weeks.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("commitments", sa.Column("last_day", sa.Date(), nullable=True), schema="planner")
    op.add_column(
        "commitments",
        sa.Column("skipped_days", postgresql.ARRAY(sa.Date()), server_default="{}", nullable=False),
        schema="planner",
    )
    op.create_check_constraint(
        "ck_commitments_days_if_repeats",
        "commitments",
        "repeats IS NOT NULL OR (last_day IS NULL AND skipped_days = '{}')",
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
        "ck_commitments_days_if_repeats", "commitments", schema="planner", type_="check"
    )
    op.drop_column("commitments", "skipped_days", schema="planner")
    op.drop_column("commitments", "last_day", schema="planner")
