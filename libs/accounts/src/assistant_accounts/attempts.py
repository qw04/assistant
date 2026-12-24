"""Sign-ins that were started and have gone to Google.

Each is tied to the browser that started it by a secret in a cookie, and to the
answer by `state`. It can be finished once, within ten minutes.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_accounts.models import GoogleAttemptRow
from assistant_accounts.secrets import hash_of, new_secret

ATTEMPT_LASTS = timedelta(minutes=10)


@dataclass(frozen=True)
class Checks:
    """What Google's answer to one attempt has to match."""

    nonce: str
    """Comes back inside the signed answer."""
    verifier: str
    """Proves to Google that whoever started the attempt is finishing it (PKCE)."""


@dataclass(frozen=True)
class Attempt:
    secret: str
    """For the browser's cookie."""
    state: str
    """Goes to Google and comes back in the address."""
    checks: Checks


class AttemptStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def start(self, now: datetime) -> Attempt:
        attempt = Attempt(
            secret=new_secret(),
            state=new_secret(),
            checks=Checks(nonce=new_secret(), verifier=new_secret()),
        )
        async with self._sessions.begin() as session:
            old = GoogleAttemptRow.started_at <= now - ATTEMPT_LASTS
            await session.execute(delete(GoogleAttemptRow).where(old))
            session.add(
                GoogleAttemptRow(
                    secret_hash=hash_of(attempt.secret),
                    state_hash=hash_of(attempt.state),
                    nonce=attempt.checks.nonce,
                    verifier=attempt.checks.verifier,
                    started_at=now,
                )
            )
        return attempt

    async def finish(self, secret: str, state: str, now: datetime) -> Checks | None:
        """Use the attempt up. None if this browser didn't start it, or it is used or too old."""
        async with self._sessions.begin() as session:
            found = await session.execute(
                delete(GoogleAttemptRow)
                .where(
                    GoogleAttemptRow.secret_hash == hash_of(secret),
                    GoogleAttemptRow.state_hash == hash_of(state),
                    GoogleAttemptRow.started_at > now - ATTEMPT_LASTS,
                )
                .returning(GoogleAttemptRow.nonce, GoogleAttemptRow.verifier)
            )
            row = found.one_or_none()
            return None if row is None else Checks(nonce=row.nonce, verifier=row.verifier)
