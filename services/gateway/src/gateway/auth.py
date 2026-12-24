"""Who a request is from: the account that its browser is signed in to."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status

from assistant_accounts.sign_ins import SignInStore
from gateway import cookies
from gateway.settings import Settings

_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


@dataclass(frozen=True)
class Caller:
    user_id: str
    sign_in_id: UUID


def from_the_app(request: Request) -> None:
    """403 for a change asked for by another site's page, which would carry the cookie too."""
    settings: Settings = request.app.state.settings
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get("origin") != settings.app_address:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "changes can only be made from the app")


def _from_a_page_of(account_id: str, request: Request) -> None:
    """412 if the page was opened by another account: the app says by whom with each request.

    A tab can stay open while someone else signs in to the same browser. The cookie is then theirs,
    and what is typed in that tab would be saved as theirs.
    """
    if request.headers.get("x-opened-by", account_id) != account_id:
        raise HTTPException(
            status.HTTP_412_PRECONDITION_FAILED, "this page was opened by another account"
        )


async def current_caller(request: Request) -> Caller:
    """The signed-in account. Else 401."""
    if secret := cookies.SIGN_IN.read(request):
        from_the_app(request)
        sign_ins: SignInStore = request.app.state.sign_ins
        clock: Callable[[], datetime] = request.app.state.planner_clock
        used = await sign_ins.use(secret, clock())
        if used is not None:
            if used.noted:
                request.state.keep_signed_in = secret
            _from_a_page_of(used.account_id, request)
            return Caller(used.account_id, used.id)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")


CurrentCaller = Annotated[Caller, Depends(current_caller)]


async def current_owner(caller: CurrentCaller) -> str:
    """The user id whose data the request is about."""
    return caller.user_id


Owner = Annotated[str, Depends(current_owner)]
