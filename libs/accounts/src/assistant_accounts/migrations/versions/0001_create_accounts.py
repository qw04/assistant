"""Create accounts, their links to Google and their sign-ins.

Revision ID: 0001
Revises:
Create Date: 2026-12-24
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
        "accounts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("let_in_at", sa.DateTime(timezone=True), nullable=False),
        schema="accounts",
    )
    op.create_index(
        "uq_accounts_email", "accounts", [sa.text("lower(email)")], unique=True, schema="accounts"
    )
    op.create_table(
        "google_links",
        sa.Column("subject", sa.String(255), primary_key=True),
        sa.Column(
            "account_id",
            sa.String(64),
            sa.ForeignKey("accounts.accounts.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        schema="accounts",
    )
    op.create_table(
        "google_attempts",
        sa.Column("secret_hash", sa.String(64), primary_key=True),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(64), nullable=False),
        sa.Column("verifier", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        schema="accounts",
    )
    op.create_table(
        "sign_ins",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id", sa.String(64), sa.ForeignKey("accounts.accounts.id"), nullable=False
        ),
        sa.Column("secret_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("browser", sa.String(200), nullable=True),
        sa.Column("signed_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        schema="accounts",
    )
    op.create_index("ix_sign_ins_account", "sign_ins", ["account_id"], schema="accounts")


def downgrade() -> None:
    op.drop_table("sign_ins", schema="accounts")
    op.drop_table("google_attempts", schema="accounts")
    op.drop_table("google_links", schema="accounts")
    op.drop_table("accounts", schema="accounts")
