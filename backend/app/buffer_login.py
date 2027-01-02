"""The sign-in of each company at Buffer (OAuth with PKCE), and its tokens.

A person presses "Sign in to Buffer", signs in on Buffer's own page and agrees.
Buffer sends the browser back with a code, which this PC changes for two tokens:

- the access token is for one hour, and goes with every question to Buffer;
- the refresh token gets the next pair. It works only once, and using an old one
  ends the whole sign-in. So the row stays locked until the new pair is saved.

Both are encrypted with TOKEN_ENCRYPTION_KEY and never leave the backend. The one
company of BUFFER_COMPANY_ID uses the key in .env instead, and needs no sign-in.

Checked on 2027-01-02: https://developers.buffer.com/guides/authentication.html
"""

import base64
import hashlib
import json
import secrets
from collections.abc import Callable
from datetime import timedelta
from typing import NamedTuple
from urllib.parse import urlencode

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.buffer import Access, BufferProblem, check_company
from app.config import settings
from app.models import BufferConnection, utc_now
from app.tenancy import CompanySession

SIGN_IN_URL = "https://auth.buffer.com/auth"
TOKEN_URL = "https://auth.buffer.com/token"
CALLBACK = "/api/accounts/buffer/callback"
SCOPES = "account:read posts:read posts:write assets:read assets:write offline_access"
SECONDS = 30
MINUTES_TO_SIGN_IN = 15
MARGIN = timedelta(minutes=5)  # a big video takes a while to upload
SIGN_IN_AGAIN = "The sign-in at Buffer has ended. Open Accounts, and sign in again."
TRY_LATER = "Buffer has a problem at the moment. Please try again later."


class SignInEnded(Exception):
    """Buffer does not accept this code or refresh token any more."""


class Started(NamedTuple):
    url: str  # of Buffer's page
    secret: str  # encrypted, for a cookie that page scripts cannot read


class Tokens(NamedTuple):
    access: str
    refresh: str
    seconds: int


def _locker() -> Fernet:
    try:
        return Fernet(settings.token_encryption_key.get_secret_value())
    except ValueError:
        raise BufferProblem("TOKEN_ENCRYPTION_KEY in .env is missing or wrong.") from None


def _encrypt(text: str) -> str:
    return _locker().encrypt(text.encode()).decode()


def uses_key(company_id: int) -> bool:
    return (
        bool(settings.buffer_api_key.get_secret_value())
        and settings.buffer_company_id == company_id
    )


def is_offered() -> bool:
    """Whether the person who runs MarketMind registered it at Buffer."""
    return (
        settings.social_mode_default == "buffer"
        and bool(settings.buffer_client_id)
        and bool(settings.buffer_client_secret.get_secret_value())
    )


def redirect_url() -> str:
    """Must be registered at Buffer, letter for letter."""
    return settings.buffer_redirect_url or settings.frontend_url + CALLBACK


def start(company_id: int, user_id: int) -> Started:
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": settings.buffer_client_id,
        "redirect_uri": redirect_url(),
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
        "prompt": "consent",
    }
    about = {"state": state, "verifier": verifier, "for": [company_id, user_id]}
    return Started(f"{SIGN_IN_URL}?{urlencode(query)}", _encrypt(json.dumps(about)))


def verifier_of(secret: str | None, state: str, company_id: int, user_id: int) -> str:
    """Only the browser and person that started may finish, and only soon after."""
    try:
        text = _locker().decrypt((secret or "").encode(), ttl=MINUTES_TO_SIGN_IN * 60)
    except InvalidToken:
        raise SignInEnded from None
    about = json.loads(text)
    if about["for"] != [company_id, user_id] or not secrets.compare_digest(
        about["state"].encode(), state.encode()
    ):
        raise SignInEnded
    return about["verifier"]


def _ask(**data: str) -> Tokens:
    import httpx  # not needed while the accounts are mocks

    data |= {
        "client_id": settings.buffer_client_id,
        "client_secret": settings.buffer_client_secret.get_secret_value(),
    }
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=SECONDS)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise BufferProblem(TRY_LATER, temporary=True) from None
    body = body if isinstance(body, dict) else {}
    if response.status_code == 200:
        try:
            return Tokens(
                str(body["access_token"]),
                str(body["refresh_token"]),
                int(body["expires_in"]),
            )
        except (KeyError, TypeError, ValueError):
            raise BufferProblem(TRY_LATER, temporary=True) from None
    if body.get("error") == "invalid_grant":
        raise SignInEnded
    if response.status_code == 429 or response.status_code >= 500:
        raise BufferProblem(TRY_LATER, temporary=True)
    raise BufferProblem(
        "Buffer does not accept MarketMind itself. Check BUFFER_CLIENT_ID and"
        " BUFFER_CLIENT_SECRET in .env."
    )


def exchange(code: str, verifier: str) -> Tokens:
    return _ask(
        grant_type="authorization_code",
        code=code,
        redirect_uri=redirect_url(),
        code_verifier=verifier,
    )


def keep(row: BufferConnection, tokens: Tokens) -> None:
    row.access_token = _encrypt(tokens.access)
    row.refresh_token = _encrypt(tokens.refresh)
    row.expires_at = utc_now() + timedelta(seconds=tokens.seconds)
    row.has_ended = False


def locked(db: CompanySession) -> BufferConnection | None:
    return db.scalar(
        select(BufferConnection)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def access(db: CompanySession, company_id: int) -> Access:
    """What this company may use right now. Saves the session."""
    if uses_key(company_id):
        return Access(settings.buffer_api_key.get_secret_value())
    if not is_offered():
        check_company(company_id)
    db.commit()  # so that nothing else is locked while Buffer is asked
    row = locked(db)
    if row is None:
        db.commit()
        raise BufferProblem("Open Accounts, and sign in to Buffer first.")
    try:
        if row.has_ended:
            raise SignInEnded
        if row.expires_at <= utc_now() + MARGIN:
            old = _locker().decrypt(row.refresh_token.encode()).decode()
            keep(row, _ask(grant_type="refresh_token", refresh_token=old))
        return Access(_locker().decrypt(row.access_token.encode()).decode(), True)
    except (SignInEnded, InvalidToken):
        row.has_ended = True
        raise BufferProblem(SIGN_IN_AGAIN) from None
    finally:
        db.commit()


def for_worker(
    open_session: Callable[[], CompanySession], company_id: int
) -> Callable[[], Access]:
    """Asked only when it is needed, in a session of its own."""

    def find() -> Access:
        with open_session() as db:
            db.enter_company(company_id)
            return access(db, company_id)

    return find
