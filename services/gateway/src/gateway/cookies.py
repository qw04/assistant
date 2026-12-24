"""The two cookies there are, both only for signing in. Scripts can't read either."""

from datetime import timedelta

from fastapi import HTTPException, Request, Response, status

from assistant_accounts.attempts import ATTEMPT_LASTS
from assistant_accounts.sign_ins import ENDS_AFTER_UNUSED
from gateway.settings import Settings


class SecretCookie:
    def __init__(self, name: str, lasts: timedelta) -> None:
        self._name = name
        self._lasts = lasts

    def read(self, request: Request) -> str | None:
        """What the cookie holds. 400 if it was sent twice, since only one can be this app's.

        Not from `request.cookies`, which is lenient: it takes other names for this one, and the
        last of two.
        """
        name = self._full_name(request)
        sent = ";".join(request.headers.getlist("cookie")).split(";")
        pairs = [pair.strip(" \t").partition("=") for pair in sent]
        found = [value for key, _, value in pairs if key == name]
        if len(found) > 1:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "the browser sent two cookies for signing in: clear the cookies of this address, "
                "then sign in again",
            )
        return found[0] if found else None

    def set(self, request: Request, response: Response, secret: str) -> None:
        response.set_cookie(
            self._full_name(request),
            secret,
            max_age=int(self._lasts.total_seconds()),
            secure=_is_https(request),
            httponly=True,
            samesite="lax",  # not strict: the way back from Google comes from another site
        )

    def clear(self, request: Request, response: Response) -> None:
        response.delete_cookie(
            self._full_name(request), secure=_is_https(request), httponly=True, samesite="lax"
        )

    def _full_name(self, request: Request) -> str:
        """`__Host-` stops other addresses under the same domain from setting the cookie."""
        return f"__Host-{self._name}" if _is_https(request) else self._name


def _is_https(request: Request) -> bool:
    """Decided by the app's address: Safari refuses secure cookies from http://localhost."""
    settings: Settings = request.app.state.settings
    return settings.app_address.startswith("https://")


SIGN_IN = SecretCookie("sign_in", ENDS_AFTER_UNUSED)
GOOGLE_ATTEMPT = SecretCookie("google_attempt", ATTEMPT_LASTS)
