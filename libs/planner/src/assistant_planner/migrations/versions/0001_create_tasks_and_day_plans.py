"""Create tasks, blocks, day plan versions and the owners' change counters.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_counters",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("last_change", sa.BigInteger(), nullable=False),
        schema="planner",
    )
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("duration_minutes > 0", name="ck_tasks_duration_positive"),
        schema="planner",
    )
    op.create_index(
        "ix_tasks_user_change_number", "tasks", ["user_id", "change_number"], schema="planner"
    )
    op.create_table(
        "blocks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("planner.tasks.id"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("ends_at > starts_at", name="ck_blocks_ends_after_start"),
        schema="planner",
    )
    op.create_index("ix_blocks_task", "blocks", ["task_id"], schema="planner")
    op.create_index(
        "ix_blocks_user_change_number", "blocks", ["user_id", "change_number"], schema="planner"
    )
    op.create_table(
        "day_plans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("user_id", "day", "version", name="uq_day_plans_user_day_version"),
        schema="planner",
    )
    op.create_table(
        "day_plan_blocks",
        sa.Column(
            "day_plan_id", sa.Uuid(), sa.ForeignKey("planner.day_plans.id"), primary_key=True
        ),
        sa.Column("block_id", sa.Uuid(), sa.ForeignKey("planner.blocks.id"), primary_key=True),
        schema="planner",
    )


def downgrade() -> None:
    for table in ("day_plan_blocks", "day_plans", "blocks", "tasks", "change_counters"):
        op.drop_table(table, schema="planner")
