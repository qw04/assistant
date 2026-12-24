"""Tables in the `accounts` schema. Only this package reads or writes them."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, MetaData, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(schema="accounts")


class AccountRow(Base):
    """The other schemas know an account only by its id, as `user_id`."""

    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str | None] = mapped_column(String(200))
    let_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


Index("uq_accounts_email", func.lower(AccountRow.email), unique=True)


class GoogleLinkRow(Base):
    """One way in to an account. `subject` is Google's permanent id for the person."""

    __tablename__ = "google_links"

    subject: Mapped[str] = mapped_column(String(255), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey(AccountRow.id), unique=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GoogleAttemptRow(Base):
    """A browser that was sent to Google and isn't back yet. It says nothing about who."""

    __tablename__ = "google_attempts"

    secret_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    state_hash: Mapped[str] = mapped_column(String(64))
    nonce: Mapped[str] = mapped_column(String(64))
    verifier: Mapped[str] = mapped_column(String(64))
    leads_to: Mapped[str] = mapped_column(String(500))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignInRow(Base):
    """One browser that is signed in. Ending a sign-in removes its row."""

    __tablename__ = "sign_ins"
    __table_args__ = (Index("ix_sign_ins_account", "account_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey(AccountRow.id))
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    browser: Mapped[str | None] = mapped_column(String(200))
    signed_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
