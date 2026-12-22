"""Create repeating tasks, link the tasks they add, and let those lapse.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _text_enum(*values: str, name: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def _set_statuses(*values: str) -> None:
    op.drop_constraint("task_status", "tasks", schema="planner", type_="check")
    op.create_check_constraint(
        "task_status", "tasks", sa.column("status").in_(values), schema="planner"
    )


def upgrade() -> None:
    op.create_table(
        "repeating_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("activity", sa.String(100), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "importance",
            _text_enum("low", "normal", "high", name="repeating_task_importance"),
            nullable=True,
        ),
        sa.Column(
            "repeats", _text_enum("daily", "weekly", name="repeating_task_repeats"), nullable=False
        ),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("deadline_time", sa.Time(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("change_number", sa.BigInteger(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("duration_minutes > 0", name="ck_repeating_tasks_duration_positive"),
        schema="planner",
    )
    op.create_index(
        "ix_repeating_tasks_user_change_number",
        "repeating_tasks",
        ["user_id", "change_number"],
        schema="planner",
    )
    op.add_column(
        "tasks",
        sa.Column(
            "repeating_task_id",
            sa.Uuid(),
            sa.ForeignKey("planner.repeating_tasks.id"),
            nullable=True,
        ),
        schema="planner",
    )
    op.add_column("tasks", sa.Column("occurs_on", sa.Date(), nullable=True), schema="planner")
    op.add_column("tasks", sa.Column("next_on", sa.Date(), nullable=True), schema="planner")
    op.create_check_constraint(
        "ck_tasks_repeating",
        "tasks",
        "num_nonnulls(repeating_task_id, occurs_on, next_on) = 0 OR (num_nonnulls(repeating_task_id, occurs_on) = 2 AND (next_on IS NULL OR next_on > occurs_on))",
        schema="planner",
    )
    op.create_unique_constraint(
        "uq_tasks_repeating_task_day", "tasks", ["repeating_task_id", "occurs_on"], schema="planner"
    )
    _set_statuses("open", "completed", "cancelled", "lapsed")


def downgrade() -> None:
    op.execute("UPDATE planner.tasks SET status = 'cancelled' WHERE status = 'lapsed'")
    _set_statuses("open", "completed", "cancelled")
    op.drop_constraint("ck_tasks_repeating", "tasks", schema="planner", type_="check")
    for column in ("next_on", "occurs_on", "repeating_task_id"):
        op.drop_column("tasks", column, schema="planner")
    op.drop_table("repeating_tasks", schema="planner")
