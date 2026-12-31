"""Password hashing and secret tokens."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id with the OWASP settings of 19 MB and 2 rounds: strong, but light
# enough that several logins at once do not fill the memory of a small PC.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)

# Checked when an email is unknown, so that the answer takes equally long
# and does not reveal which emails have an account.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def password_matches(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Tokens are stored only as hashes, so a database leak does not expose them."""
    return hashlib.sha256(token.encode()).hexdigest()
