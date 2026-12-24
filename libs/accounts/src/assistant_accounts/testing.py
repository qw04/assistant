"""A stand-in for Google, so tests need no Google account."""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey

from assistant_accounts.google import EXCHANGE, KEYS, GooglePerson
from assistant_accounts.secrets import new_secret
from assistant_accounts.sign_ins import SignInStore
from assistant_accounts.store import AccountStore

CLIENT_ID = "assistant.apps.googleusercontent.com"
CLIENT_SECRET = new_secret()


def _new_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@dataclass(frozen=True)
class Person:
    """Someone with a Google account."""

    subject: str
    email: str
    name: str = "Ada"
    email_verified: bool = True


ADA = Person("1001", "ada@example.com", "Ada")
BOB = Person("1002", "bob@example.com", "Bob")


async def signed_in(
    accounts: AccountStore,
    sign_ins: SignInStore,
    person: Person,
    now: datetime,
    browser: str | None = None,
) -> str:
    """Let someone in and sign them in without going to Google. What their cookie holds."""
    await accounts.let_in(person.email, now)
    known_as = GooglePerson(person.subject, person.email, person.email_verified, person.name)
    return await sign_ins.start(await accounts.account_of(known_as, now), browser, now)


@dataclass
class _Allowed:
    person: Person
    asked: dict[str, str]


@dataclass
class StandInGoogle:
    """Answers as Google documents it. Tests change the fields to make it answer wrongly."""

    claims: dict[str, Any] = field(default_factory=dict)
    """Put over the ones a good answer has. None leaves one out."""
    signing_key: RSAPrivateKey = field(default_factory=_new_key)
    key_id: str = "1"
    """The key a token says it is signed with. Google lists only the first."""
    failure: httpx.Response | httpx.HTTPError | None = None
    """What every request gets instead of an answer."""
    codes_last: bool = False
    """The real Google takes each code once. On, codes can be used again."""
    answers: list[str] = field(default_factory=list)
    """Every code and token given out."""

    def __post_init__(self) -> None:
        self._published_key = self.signing_key.public_key()
        self._codes: dict[str, _Allowed] = {}

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def allow(self, sign_in_page: str, person: Person) -> str:
        """The person signs in on Google's page. Returns the address Google sends them to."""
        asked = dict(httpx.URL(sign_in_page).params)
        code = f"code-{len(self.answers)}"
        self.answers.append(code)
        self._codes[code] = _Allowed(person, asked)
        return str(httpx.URL(asked["redirect_uri"], params={"code": code, "state": asked["state"]}))

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if isinstance(self.failure, httpx.HTTPError):
            raise self.failure
        if self.failure is not None:
            return self.failure
        return {KEYS: self._keys, EXCHANGE: self._exchange}[str(request.url)](request)

    def _keys(self, _request: httpx.Request) -> httpx.Response:
        key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self._published_key))
        return httpx.Response(200, json={"keys": [key | {"kid": "1", "alg": "RS256"}]})

    def _exchange(self, request: httpx.Request) -> httpx.Response:
        sent = dict(parse_qsl(request.content.decode()))
        code = sent.get("code", "")
        allowed = self._codes.get(code)
        challenge = hashlib.sha256(sent.get("code_verifier", "").encode()).digest()
        if (
            allowed is None
            or sent.get("grant_type") != "authorization_code"
            or sent.get("client_id") != allowed.asked["client_id"]
            or sent.get("client_secret") != CLIENT_SECRET
            or sent.get("redirect_uri") != allowed.asked["redirect_uri"]
            or base64.urlsafe_b64encode(challenge).decode().rstrip("=")
            != allowed.asked["code_challenge"]
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        if not self.codes_last:
            del self._codes[code]
        tokens = {"id_token": self._id_token(allowed), "access_token": f"access-{code}"}
        self.answers.extend(tokens.values())
        return httpx.Response(200, json=tokens | {"token_type": "Bearer", "expires_in": 3599})

    def _id_token(self, allowed: _Allowed) -> str:
        now = datetime.now(UTC)  # not a test's clock: how long an answer lasts is real time
        claims = {
            "iss": "https://accounts.google.com",
            "aud": allowed.asked["client_id"],
            "sub": allowed.person.subject,
            "email": allowed.person.email,
            "email_verified": allowed.person.email_verified,
            "name": allowed.person.name,
            "nonce": allowed.asked["nonce"],
            "iat": now,
            "exp": now + timedelta(hours=1),
        } | self.claims
        given = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(given, self.signing_key, algorithm="RS256", headers={"kid": self.key_id})
