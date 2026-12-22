"""Let tasks name an activity, and keep the check-ins of blocks.

0005 is set aside for calendar import, which is being built at the same time.

Revision ID: 0006
Revises: 0004
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("activity", sa.String(100), nullable=True), schema="planner")
    op.create_table(
        "check_ins",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("block_id", sa.Uuid(), sa.ForeignKey("planner.blocks.id"), nullable=False),
        sa.Column(
            "outcome",
            sa.Enum(
                "done",
                "need_more_time",
                "didnt_start",
                name="check_in_outcome",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("actual_minutes", sa.Integer(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("actual_minutes > 0", name="ck_check_ins_minutes_positive"),
        sa.CheckConstraint(
            "(outcome = 'didnt_start') = (actual_minutes IS NULL)",
            name="ck_check_ins_minutes_if_started",
        ),
        schema="planner",
    )
    op.create_index("ix_check_ins_block_id", "check_ins", ["block_id", "id"], schema="planner")


def downgrade() -> None:
    op.drop_table("check_ins", schema="planner")
    op.drop_column("tasks", "activity", schema="planner")
