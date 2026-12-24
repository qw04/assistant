"""Random ids that work like passwords. The database only ever holds their hashes."""

import hashlib
import secrets


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def hash_of(secret: str) -> str:
    """A plain hash is enough: a secret this long and random can't be guessed from it."""
    return hashlib.sha256(secret.encode()).hexdigest()
