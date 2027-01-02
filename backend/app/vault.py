"""Keeps the tokens of real accounts secret, and proves who started a sign-in.

TOKEN_ENCRYPTION_KEY in .env encrypts everything here. When it changes, every
company must sign in again.
"""

import json
import secrets
from typing import NamedTuple

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings
from app.provider import Problem

MINUTES_TO_SIGN_IN = 15


class Unreadable(Exception):
    """Made with another key, changed, or too old."""


class Ticket(NamedTuple):
    state: str  # goes to the other website, which sends it back
    secret: str  # encrypted, for a cookie that page scripts cannot read


def _locker() -> Fernet:
    try:
        return Fernet(settings.token_encryption_key.get_secret_value())
    except ValueError:
        raise Problem("TOKEN_ENCRYPTION_KEY in .env is missing or wrong.") from None


def encrypt(text: str) -> str:
    return _locker().encrypt(text.encode()).decode()


def decrypt(text: str, *, seconds: int | None = None) -> str:
    """seconds: how old it may be."""
    try:
        return _locker().decrypt(text.encode(), ttl=seconds).decode()
    except InvalidToken:
        raise Unreadable from None


def ticket(purpose: str, company_id: int, user_id: int, note: str = "") -> Ticket:
    state = secrets.token_urlsafe(32)
    about = {"state": state, "for": [purpose, company_id, user_id], "note": note}
    return Ticket(state, encrypt(json.dumps(about)))


def note_of(
    secret: str | None, state: str, purpose: str, company_id: int, user_id: int
) -> str:
    """Only the browser and person that started may finish, and only soon after."""
    about = json.loads(decrypt(secret or "", seconds=MINUTES_TO_SIGN_IN * 60))
    if about["for"] != [purpose, company_id, user_id] or not secrets.compare_digest(
        about["state"].encode(), state.encode()
    ):
        raise Unreadable
    return about["note"]
