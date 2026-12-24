"""Who a request is from: a browser that is signed in, or whoever holds the API token."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from assistant_accounts.sign_ins import SignInStore
from gateway import cookies
from gateway.settings import Settings

_bearer = HTTPBearer(auto_error=False)
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


@dataclass(frozen=True)
class Caller:
    user_id: str
    sign_in_id: UUID | None
    """None if the request carries the API token instead."""


def from_the_app(request: Request) -> None:
    """403 for a change asked for by another site's page, which would carry the cookie too."""
    settings: Settings = request.app.state.settings
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get("origin") != settings.app_address:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "changes can only be made from the app")


async def current_caller(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Caller:
    """The signed-in account, or the owner if the request carries the API token. Else 401."""
    settings: Settings = request.app.state.settings
    if credentials is not None:
        expected = settings.api_token.get_secret_value().encode()
        if secrets.compare_digest(credentials.credentials.encode(), expected):
            return Caller(settings.owner_user_id, None)
    elif secret := cookies.SIGN_IN.read(request):
        from_the_app(request)
        sign_ins: SignInStore = request.app.state.sign_ins
        clock: Callable[[], datetime] = request.app.state.planner_clock
        used = await sign_ins.use(secret, clock())
        if used is not None:
            if used.noted:
                request.state.keep_signed_in = secret
            return Caller(used.account_id, used.id)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not signed in",
        headers={"WWW-Authenticate": "Bearer"},
    )


CurrentCaller = Annotated[Caller, Depends(current_caller)]


async def current_owner(caller: CurrentCaller) -> str:
    """The user id whose data the request is about."""
    return caller.user_id


Owner = Annotated[str, Depends(current_owner)]
