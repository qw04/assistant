"""Where people are signed in. The browser holds a secret; only its hash is kept here."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_accounts.models import SignInRow
from assistant_accounts.secrets import hash_of, new_secret

ENDS_AFTER_UNUSED = timedelta(days=30)
_NOTE_USE_EVERY = timedelta(minutes=1)
"""How often use is written down, so that a busy page doesn't write on every request."""
_LONGEST_BROWSER = 200


@dataclass(frozen=True)
class SignIn:
    id: UUID
    browser: str | None
    """What it says it is, in its own words."""
    signed_in_at: datetime
    last_used_at: datetime


@dataclass(frozen=True)
class UsedSignIn:
    id: UUID
    account_id: str
    noted: bool
    """Whether this use was written down, so the browser should keep its cookie for longer."""


class SignInStore:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], lasts_at_most: timedelta
    ) -> None:
        self._sessions = sessions
        self._lasts_at_most = lasts_at_most

    def _still_lasts(self, now: datetime) -> ColumnElement[bool]:
        return and_(
            SignInRow.last_used_at > now - ENDS_AFTER_UNUSED,
            SignInRow.signed_in_at > now - self._lasts_at_most,
        )

    async def start(self, account_id: str, browser: str | None, now: datetime) -> str:
        """Sign a browser in. The secret returned is for its cookie and is kept nowhere else."""
        secret = new_secret()
        async with self._sessions.begin() as session:
            await session.execute(delete(SignInRow).where(not_(self._still_lasts(now))))
            session.add(
                SignInRow(
                    id=uuid.uuid4(),
                    account_id=account_id,
                    secret_hash=hash_of(secret),
                    browser=browser[:_LONGEST_BROWSER] if browser else None,
                    signed_in_at=now,
                    last_used_at=now,
                )
            )
        return secret

    async def use(self, secret: str, now: datetime) -> UsedSignIn | None:
        """The sign-in this secret belongs to, which now lasts for longer. None if it ended."""
        async with self._sessions.begin() as session:
            row = await session.scalar(
                select(SignInRow).where(
                    SignInRow.secret_hash == hash_of(secret), self._still_lasts(now)
                )
            )
            if row is None:
                return None
            noted = now - row.last_used_at >= _NOTE_USE_EVERY
            if noted:
                # Not through the row, which fails if the sign-in is ended meanwhile.
                await session.execute(
                    update(SignInRow)
                    .where(SignInRow.id == row.id)
                    .values(last_used_at=now)
                    .execution_options(synchronize_session=False)
                )
            return UsedSignIn(row.id, row.account_id, noted)

    async def list(self, account_id: str, now: datetime) -> Sequence[SignIn]:
        """Where this account is signed in, the last used first."""
        async with self._sessions() as session:
            rows = await session.scalars(
                select(SignInRow)
                .where(SignInRow.account_id == account_id, self._still_lasts(now))
                .order_by(SignInRow.last_used_at.desc(), SignInRow.id)
            )
            return [
                SignIn(
                    id=r.id,
                    browser=r.browser,
                    signed_in_at=r.signed_in_at,
                    last_used_at=r.last_used_at,
                )
                for r in rows
            ]

    async def end(self, account_id: str, sign_in_id: UUID) -> None:
        """End one of the account's sign-ins, if it is still there."""
        async with self._sessions.begin() as session:
            await session.execute(
                delete(SignInRow).where(
                    SignInRow.account_id == account_id, SignInRow.id == sign_in_id
                )
            )

    async def end_others(self, account_id: str, current: UUID) -> str | None:
        """End all the account's sign-ins but the current one, which gets the secret returned.

        So whoever has a copy of its old secret is signed out too. None if it ended meanwhile, and
        then the others stay.
        """
        secret = new_secret()
        async with self._sessions.begin() as session:
            renewed = await session.scalar(
                update(SignInRow)
                .where(SignInRow.account_id == account_id, SignInRow.id == current)
                .values(secret_hash=hash_of(secret))
                .returning(SignInRow.id)
            )
            if renewed is None:
                return None
            await session.execute(
                delete(SignInRow).where(SignInRow.account_id == account_id, SignInRow.id != current)
            )
        return secret

    async def end_with_secret(self, secret: str) -> None:
        """Sign out the browser that holds this secret."""
        async with self._sessions.begin() as session:
            await session.execute(delete(SignInRow).where(SignInRow.secret_hash == hash_of(secret)))
