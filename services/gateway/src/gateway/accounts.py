"""Signing in with Google, signing out, and where an account is signed in."""

import re
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from starlette.datastructures import URL

from assistant_accounts.attempts import AttemptStore
from assistant_accounts.google import Google, GoogleRefusedError, GoogleUnreachableError
from assistant_accounts.sign_ins import SignInStore
from assistant_accounts.store import AccountStore, NotLetInError
from gateway import cookies
from gateway.auth import CurrentCaller, Owner, current_caller, from_the_app
from gateway.schemas import AccountOut, SignInOut
from gateway.slowing import is_too_often

log = structlog.get_logger()
router = APIRouter(tags=["account"])

type Problem = Literal[
    "not-let-in", "cancelled", "over", "bad-answer", "no-answer", "too-often", "not-set-up"
]
"""Why a sign-in failed. The app's sign-in page says each in plain words (web/src/account/)."""

_FIRST_PAGE = "/app/"
_PAGE_OF_THE_APP = re.compile(r"/app/[!-~]{0,490}")
_GOES_UP = re.compile(r"[/\\](\.|%2e){2}([/\\?#]|$)", re.IGNORECASE)
_LEADS_BACK: dict[int | str, dict[str, Any]] = {
    303: {"description": "To Google or the app; to its sign-in page with a `problem` if it failed"}
}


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


Attempts = Annotated[AttemptStore, Depends(_attempts)]
Accounts = Annotated[AccountStore, Depends(_accounts)]
SignIns = Annotated[SignInStore, Depends(_sign_ins)]


@router.get(
    "/auth/google",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses=_LEADS_BACK,
)
async def sign_in_with_google(
    request: Request,
    attempts: Attempts,
    then: Annotated[str, Query(description="The page of the app to open afterwards")] = "",
) -> RedirectResponse:
    """Open this in the browser to sign in. It leads to Google's own page."""
    # Only to a page of the app, so that a link to here can't lead anywhere else.
    in_the_app = _PAGE_OF_THE_APP.fullmatch(then) and not _GOES_UP.search(then)
    leads_to = then if in_the_app else _FIRST_PAGE
    google: Google | None = request.app.state.google
    if is_too_often(request):
        return _turned_away("too-often", leads_to)
    if google is None:
        return _turned_away("not-set-up", leads_to)
    attempt = await attempts.start(leads_to, _now(request))
    response = RedirectResponse(google.sign_in_page(attempt), status.HTTP_303_SEE_OTHER)
    cookies.GOOGLE_ATTEMPT.set(request, response, attempt.secret)
    return response


@router.get(
    "/auth/google/callback",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses=_LEADS_BACK,
)
async def back_from_google(
    request: Request,
    attempts: Attempts,
    accounts: Accounts,
    sign_ins: SignIns,
    code: str = "",
    state: str = "",
) -> RedirectResponse:
    """Where Google sends the browser. Signs it in and leads to the app."""
    google: Google | None = request.app.state.google
    if is_too_often(request):
        return _turned_away("too-often")
    if google is None:
        return _turned_away("not-set-up")
    now = _now(request)
    secret = cookies.GOOGLE_ATTEMPT.read(request)
    attempt = await attempts.finish(secret, state, now) if secret else None
    if attempt is None:
        return _turned_away("over")
    if not code:
        return _turned_away("cancelled", attempt.leads_to)
    try:
        person = await google.person(code, attempt.checks)
        account_id = await accounts.account_of(person, now)
    except GoogleRefusedError as error:
        return _turned_away("bad-answer", attempt.leads_to, str(error))
    except GoogleUnreachableError as error:
        return _turned_away("no-answer", attempt.leads_to, str(error))
    except NotLetInError:
        return _turned_away("not-let-in", attempt.leads_to)
    if before := cookies.SIGN_IN.read(request):
        await sign_ins.end_with_secret(before)  # this browser is about to forget it
    response = RedirectResponse(attempt.leads_to, status.HTTP_303_SEE_OTHER)
    cookies.GOOGLE_ATTEMPT.clear(request, response)
    cookies.SIGN_IN.set(
        request,
        response,
        await sign_ins.start(account_id, request.headers.get("user-agent"), now),
    )
    log.info("auth.signed_in")
    return response


def _turned_away(
    problem: Problem, leads_to: str = _FIRST_PAGE, why: str | None = None
) -> RedirectResponse:
    """To the app's sign-in page, which says what went wrong and can try again."""
    log.warning("auth.sign_in_refused", problem=problem, why=why)
    page = URL("/app/sign-in").include_query_params(problem=problem, then=leads_to)
    return RedirectResponse(page, status.HTTP_303_SEE_OTHER)


@router.post(
    "/auth/sign-out", dependencies=[Depends(from_the_app)], status_code=status.HTTP_204_NO_CONTENT
)
async def sign_out(request: Request, response: Response, sign_ins: SignIns) -> None:
    """Sign this browser out. Doing it again is fine."""
    if secret := cookies.SIGN_IN.read(request):
        await sign_ins.end_with_secret(secret)
    cookies.SIGN_IN.clear(request, response)


@router.get("/account")
async def read_account(owner: Owner, accounts: Accounts) -> AccountOut:
    """The account you are signed in to."""
    account = await accounts.get(owner)
    return AccountOut(id=account.id, email=account.email, name=account.name)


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


@router.post(
    "/sign-ins/end-others",
    dependencies=[Depends(current_caller)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def end_other_sign_ins(request: Request, response: Response, sign_ins: SignIns) -> None:
    """Sign out everywhere but in this browser, whose cookie changes: a copy stops working."""
    secret = cookies.SIGN_IN.read(request)
    renewed = await sign_ins.end_others(secret) if secret else None
    if renewed is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    cookies.SIGN_IN.set(request, response, renewed)
