"""Letting people in, and finding the account a person at Google belongs to."""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_accounts.google import GooglePerson
from assistant_accounts.models import AccountRow, GoogleLinkRow

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_LONGEST_EMAIL = 320
_LONGEST_NAME = 200


class NotLetInError(Exception):
    """This person has no account. Nothing about them was kept."""


class InvalidEmailError(ValueError):
    """The text isn't an email address."""


class LetIn(Enum):
    FIRST = auto()
    """A new account, which has the data saved before there were accounts."""
    NEW = auto()
    ALREADY = auto()


@dataclass(frozen=True)
class Account:
    id: str
    email: str
    name: str | None


class AccountStore:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], first_id: str | None = None
    ) -> None:
        """`first_id` is the user id that has the data saved before there were accounts.

        Only letting people in needs it.
        """
        self._sessions = sessions
        self._first_id = first_id

    async def get(self, account_id: str) -> Account:
        async with self._sessions() as session:
            row = await session.get_one(AccountRow, account_id)
            return Account(id=row.id, email=row.email, name=row.name)

    async def ids(self) -> Sequence[str]:
        """Every account's id, for work that is done for all of them."""
        async with self._sessions() as session:
            return (await session.scalars(select(AccountRow.id))).all()

    async def let_in(self, email: str, now: datetime) -> LetIn:
        """Make an account for this address, which its first sign-in links to Google."""
        email = email.strip()
        if len(email) > _LONGEST_EMAIL or not _EMAIL.fullmatch(email):
            raise InvalidEmailError
        async with self._sessions.begin() as session:
            await _lock_accounts(session)
            if await _with_email(session, email) is not None:
                return LetIn.ALREADY
            # Not whether there are no accounts: the first may have been taken back since.
            account_id, first = str(uuid.uuid4()), False
            if self._first_id and await session.get(AccountRow, self._first_id) is None:
                account_id, first = self._first_id, True
            session.add(AccountRow(id=account_id, email=email, name=None, let_in_at=now))
            return LetIn.FIRST if first else LetIn.NEW

    async def undo_let_in(self, email: str) -> bool:
        """Take back letting someone in, such as at a mistyped address.

        False if there is no such account, or if someone has already signed in to it.
        """
        async with self._sessions.begin() as session:
            await _lock_accounts(session)
            row = await _with_email(session, email.strip())
            if row is None or await _is_linked(session, row.id):
                return False
            await session.execute(delete(AccountRow).where(AccountRow.id == row.id))
            return True

    async def account_of(self, person: GooglePerson, now: datetime) -> str:
        """The id of this person's account, which their first sign-in links to them.

        They are known by Google's permanent id from then on. The address and name kept
        with the account follow what Google says.
        """
        async with self._sessions.begin() as session:
            await _lock_accounts(session)
            link = await session.get(GoogleLinkRow, person.subject)
            same_email = await _with_email(session, person.email)
            if link is not None:
                row = await session.get_one(AccountRow, link.account_id)
            elif (
                same_email is not None
                and person.email_confirmed
                and not await _is_linked(session, same_email.id)
            ):
                row = same_email
                session.add(GoogleLinkRow(subject=person.subject, account_id=row.id, linked_at=now))
            else:
                raise NotLetInError
            if person.email_confirmed and same_email is None:
                row.email = person.email
            if person.name:
                row.name = person.name[:_LONGEST_NAME]
            return row.id


async def _lock_accounts(session: AsyncSession) -> None:
    """One change to who has an account at a time.

    So two people can't both be let in first or link the same account, and nobody is
    let in or taken back halfway through a sign-in. All of these are rare.
    """
    await session.execute(text("LOCK TABLE accounts.accounts IN SHARE ROW EXCLUSIVE MODE"))


async def _with_email(session: AsyncSession, email: str) -> AccountRow | None:
    return await session.scalar(
        select(AccountRow).where(func.lower(AccountRow.email) == func.lower(email))
    )


async def _is_linked(session: AsyncSession, account_id: str) -> bool:
    link = select(GoogleLinkRow.subject).where(GoogleLinkRow.account_id == account_id)
    return await session.scalar(link) is not None
