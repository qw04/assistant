"""Signing in with Google: OpenID Connect's server flow, asking for name and email only.

https://developers.google.com/identity/openid-connect/openid-connect

Google's tokens are read here and dropped. No error raised here holds any part of
Google's answer, because errors are logged.
"""

import base64
import hashlib
import json
import logging
import secrets
from dataclasses import dataclass

import httpx
import jwt

from assistant_accounts.attempts import Attempt, Checks

SIGN_IN_PAGE = "https://accounts.google.com/o/oauth2/v2/auth"
EXCHANGE = "https://oauth2.googleapis.com/token"
KEYS = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
TIME_LIMIT_SECONDS = 10.0
_CLOCKS_DIFFER_BY_SECONDS = 60

for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)  # httpx logs each full address


class GoogleRefusedError(Exception):
    """Google's answer can't be trusted, or Google didn't accept ours. The message says why."""


class GoogleUnreachableError(Exception):
    """Google couldn't be reached or is failing. Trying again later may work."""


@dataclass(frozen=True)
class GooglePerson:
    subject: str
    """Google's permanent id for the person. Their address can change; this can't."""
    email: str
    email_confirmed: bool
    name: str | None


class Google:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        way_back: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """`way_back` is the redirect address registered with Google. `transport` is for tests."""
        self._client_id = client_id
        self._client_secret = client_secret
        self._way_back = way_back
        self._transport = transport

    def sign_in_page(self, attempt: Attempt) -> str:
        """Where to send the browser that started this attempt."""
        challenge = hashlib.sha256(attempt.checks.verifier.encode()).digest()
        return str(
            httpx.URL(
                SIGN_IN_PAGE,
                params={
                    "response_type": "code",
                    "client_id": self._client_id,
                    "redirect_uri": self._way_back,
                    "scope": "openid email profile",
                    "state": attempt.state,
                    "nonce": attempt.checks.nonce,
                    "code_challenge": base64.urlsafe_b64encode(challenge).decode().rstrip("="),
                    "code_challenge_method": "S256",
                    "prompt": "select_account",
                },
            )
        )

    async def person(self, code: str, checks: Checks) -> GooglePerson:
        """Who signed in, once everything about Google's answer has been checked."""
        async with httpx.AsyncClient(
            transport=self._transport, timeout=TIME_LIMIT_SECONDS
        ) as client:
            tokens = await _json(
                client,
                httpx.Request(
                    "POST",
                    EXCHANGE,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "redirect_uri": self._way_back,
                        "code_verifier": checks.verifier,
                    },
                ),
            )
            keys = await _json(client, httpx.Request("GET", KEYS))
        return self._read(tokens.get("id_token"), keys, checks.nonce)

    def _read(self, id_token: object, keys: dict[str, object], nonce: str) -> GooglePerson:
        try:
            if not isinstance(id_token, str):
                raise GoogleRefusedError("no id token")
            key = jwt.PyJWKSet.from_dict(keys)[jwt.get_unverified_header(id_token).get("kid", "")]
            claims = jwt.decode(
                id_token,
                key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=ISSUERS,
                leeway=_CLOCKS_DIFFER_BY_SECONDS,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub", "nonce", "email"],
                    "strict_aud": True,
                },
            )
        except KeyError:
            raise GoogleRefusedError("signed with an unknown key") from None
        except jwt.PyJWTError as error:
            raise GoogleRefusedError(type(error).__name__) from None
        if not secrets.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
            raise GoogleRefusedError("for another sign-in")
        name = claims.get("name")
        return GooglePerson(
            subject=_short_text(claims["sub"], 255),
            email=_short_text(claims["email"], 320),
            email_confirmed=claims.get("email_verified") is True,
            name=name if isinstance(name, str) else None,
        )


def _short_text(value: object, longest: int) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= longest:
        raise GoogleRefusedError("a value isn't what Google documents")
    return value


async def _json(client: httpx.AsyncClient, request: httpx.Request) -> dict[str, object]:
    try:
        response = await client.send(request)
        if response.is_server_error:
            raise GoogleUnreachableError(f"error {response.status_code}")
        if not response.is_success:
            raise GoogleRefusedError(f"error {response.status_code}")
        answer = response.json()
    except httpx.HTTPError as error:
        raise GoogleUnreachableError(type(error).__name__) from None
    except json.JSONDecodeError, UnicodeDecodeError:
        raise GoogleUnreachableError("the answer isn't JSON") from None
    if not isinstance(answer, dict):
        raise GoogleUnreachableError("the answer isn't an object")
    return answer
