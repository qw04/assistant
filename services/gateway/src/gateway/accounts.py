"""Signing in with Google, signing out, and where an account is signed in."""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from assistant_accounts.attempts import AttemptStore
from assistant_accounts.google import Google, GoogleRefusedError, GoogleUnreachableError
from assistant_accounts.sign_ins import SignInStore
from assistant_accounts.store import AccountStore, NotLetInError
from gateway import cookies
from gateway.auth import CurrentCaller, Owner, from_the_app
from gateway.schemas import AccountOut, SignInOut
from gateway.slowing import slow_down

log = structlog.get_logger()
router = APIRouter(tags=["account"])

_NOT_NOW: dict[int | str, dict[str, Any]] = {
    429: {"description": "Too many attempts to sign in; `Retry-After` says how long to wait"},
    503: {"description": "Signing in with Google isn't set up"},
}
_TURNED_AWAY: dict[int | str, dict[str, Any]] = {
    400: {"description": "Not started in this browser, over, cancelled, or a bad answer"},
    403: {"description": "This person hasn't been let in"},
    502: {"description": "Google didn't answer"},
}
_NO_ACCOUNT: dict[int | str, dict[str, Any]] = {
    404: {"description": "The API token was used and nobody has been let in yet"}
}


def _google(request: Request) -> Google:
    google: Google | None = request.app.state.google
    if google is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "signing in with Google isn't set up"
        )
    return google


def _attempts(request: Request) -> AttemptStore:
    attempts: AttemptStore = request.app.state.attempts
    return attempts


def _accounts(request: Request) -> AccountStore:
    accounts: AccountStore = request.app.state.accounts
    return accounts


def _sign_ins(request: Request) -> SignInStore:
    sign_ins: SignInStore = request.app.state.sign_ins
    return sign_ins


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()


SignInWithGoogle = Annotated[Google, Depends(_google)]
Attempts = Annotated[AttemptStore, Depends(_attempts)]
Accounts = Annotated[AccountStore, Depends(_accounts)]
SignIns = Annotated[SignInStore, Depends(_sign_ins)]


@router.get(
    "/auth/google",
    dependencies=[Depends(slow_down)],
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses=_NOT_NOW,
)
async def sign_in_with_google(
    request: Request, google: SignInWithGoogle, attempts: Attempts
) -> RedirectResponse:
    """Open this in the browser to sign in. It leads to Google's own page."""
    attempt = await attempts.start(_now(request))
    response = RedirectResponse(google.sign_in_page(attempt), status.HTTP_303_SEE_OTHER)
    cookies.GOOGLE_ATTEMPT.set(request, response, attempt.secret)
    return response


@router.get(
    "/auth/google/callback",
    dependencies=[Depends(slow_down)],
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses=_NOT_NOW | _TURNED_AWAY,
)
async def back_from_google(
    request: Request,
    google: SignInWithGoogle,
    attempts: Attempts,
    accounts: Accounts,
    sign_ins: SignIns,
    code: str = "",
    state: str = "",
) -> RedirectResponse:
    """Where Google sends the browser. Signs it in and leads to the app."""
    now = _now(request)
    secret = cookies.GOOGLE_ATTEMPT.read(request)
    checks = await attempts.finish(secret, state, now) if secret else None
    if checks is None:
        raise _refused(status.HTTP_400_BAD_REQUEST, "this sign-in wasn't started here, or is over")
    if not code:
        raise _refused(status.HTTP_400_BAD_REQUEST, "the sign-in was cancelled")
    try:
        person = await google.person(code, checks)
        account_id = await accounts.account_of(person, now)
    except GoogleRefusedError as error:
        raise _refused(
            status.HTTP_400_BAD_REQUEST, "Google's answer can't be trusted", str(error)
        ) from None
    except GoogleUnreachableError as error:
        raise _refused(
            status.HTTP_502_BAD_GATEWAY, "Google didn't answer; try again", str(error)
        ) from None
    except NotLetInError:
        raise _refused(status.HTTP_403_FORBIDDEN, "you haven't been let in") from None
    if before := cookies.SIGN_IN.read(request):
        await sign_ins.end_with_secret(before)  # this browser is about to forget it
    response = RedirectResponse("/", status.HTTP_303_SEE_OTHER)
    cookies.GOOGLE_ATTEMPT.clear(request, response)
    cookies.SIGN_IN.set(
        request,
        response,
        await sign_ins.start(account_id, request.headers.get("user-agent"), now),
    )
    log.info("auth.signed_in")
    return response


def _refused(status_code: int, detail: str, why: str | None = None) -> HTTPException:
    log.warning("auth.sign_in_refused", reason=detail, why=why)
    return HTTPException(status_code, detail)


@router.post(
    "/auth/sign-out", dependencies=[Depends(from_the_app)], status_code=status.HTTP_204_NO_CONTENT
)
async def sign_out(request: Request, response: Response, sign_ins: SignIns) -> None:
    """Sign this browser out. Doing it again is fine."""
    if secret := cookies.SIGN_IN.read(request):
        await sign_ins.end_with_secret(secret)
    cookies.SIGN_IN.clear(request, response)


@router.get("/account", responses=_NO_ACCOUNT)
async def read_account(owner: Owner, accounts: Accounts) -> AccountOut:
    """The account you are signed in to."""
    account = await accounts.get(owner)
    if account is None:  # the API token works before anyone has an account
        raise HTTPException(status.HTTP_404_NOT_FOUND, "there is no account yet")
    return AccountOut(email=account.email, name=account.name)


@router.get("/sign-ins")
async def list_sign_ins(
    caller: CurrentCaller, sign_ins: SignIns, request: Request
) -> list[SignInOut]:
    """Where you are signed in, the last used first."""
    return [
        SignInOut.of(sign_in, current=sign_in.id == caller.sign_in_id)
        for sign_in in await sign_ins.list(caller.user_id, _now(request))
    ]


@router.delete("/sign-ins/{sign_in_id}", status_code=status.HTTP_204_NO_CONTENT)
async def end_sign_in(sign_in_id: UUID, owner: Owner, sign_ins: SignIns) -> None:
    """Sign out one browser. The answer is the same if it isn't signed in, or isn't yours."""
    await sign_ins.end(owner, sign_in_id)


@router.post("/sign-ins/end-others", status_code=status.HTTP_204_NO_CONTENT)
async def end_other_sign_ins(caller: CurrentCaller, sign_ins: SignIns) -> None:
    """Sign out everywhere but in this browser."""
    await sign_ins.end_others(caller.user_id, caller.sign_in_id)
