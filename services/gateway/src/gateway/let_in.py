"""Let a person in by the email address of their Google account.

python -m gateway.let_in ada@example.com          # they can now sign in
python -m gateway.let_in --undo ada@example.com   # after a typing mistake

The first person let in gets everything saved before there were accounts. What this
prints leaves out the address, because it ends up in the logs once hosted.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from assistant_accounts.store import AccountStore, InvalidEmailError, LetIn
from assistant_database.engine import make_engine, make_sessions
from gateway.settings import Settings

_SAID = {
    LetIn.FIRST: "They can now sign in. This is the first account, so it has all the data"
    " already saved. If the address was wrong, take it back with --undo.",
    LetIn.NEW: "They can now sign in.",
    LetIn.ALREADY: "They were already let in. Nothing changed.",
}


async def let_in(settings: Settings, email: str, *, undo: bool) -> str:
    """Do it and say what happened. Exits with a message if it can't be done."""
    engine = make_engine(settings.database_url, settings.database_password_file)
    accounts = AccountStore(make_sessions(engine), first_id=settings.owner_user_id)
    try:
        if not undo:
            return _SAID[await accounts.let_in(email, datetime.now(UTC))]
        if await accounts.undo_let_in(email):
            return "They can no longer sign in."
        sys.exit("Nothing changed: they weren't let in, or have already signed in.")
    except InvalidEmailError:
        sys.exit("That isn't an email address.")
    finally:
        await engine.dispose()


def main(arguments: Sequence[str] | None = None, settings: Settings | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m gateway.let_in", description=__doc__)
    parser.add_argument("email", help="as Google shows it on their account")
    parser.add_argument("--undo", action="store_true", help="only before their first sign-in")
    given = parser.parse_args(arguments)
    settings = settings or Settings.model_validate({})  # fields come from the environment
    print(asyncio.run(let_in(settings, given.email, undo=given.undo)))


if __name__ == "__main__":
    main()
