"""The company's accounts on social platforms: one for each platform.

In mock mode nobody signs in anywhere, and the account does not exist. Real
accounts are connected with the platform's own sign-in page, on buffer.com or directly
(meta_api.py), and chosen here. MarketMind never asks for the password of an account.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import audit, buffer_login, connections, meta, meta_login, social, vault
from app.auth import Account, Db
from app.config import settings
from app.models import (
    AccountStatus,
    BufferConnection,
    Platform,
    Post,
    PostStatus,
    SocialAccount,
    User,
    utc_now,
)
from app.permissions import Permission, require
from app.platforms import NAMES
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.provider import Problem
from app.schemas import (
    SignInPage,
    SignInState,
    SignInStatus,
    ContentVersion,
    SocialAccountConnect,
    SocialAccountInfo,
    SocialChannel,
)
from app.tenancy import CompanySession

router = APIRouter(prefix="/accounts", tags=["social accounts"])
CanView = Depends(require(Permission.VIEW_COMPANY))
Viewer = Annotated[Account, CanView]
Connector = Annotated[Account, Depends(require(Permission.CONNECT_ACCOUNTS))]


def _list(db: CompanySession) -> list[SocialAccountInfo]:
    rows = db.execute(
        select(SocialAccount, User.full_name).join(
            User, User.id == SocialAccount.connected_by_id
        )
    ).all()
    found = {account.platform: (account, name) for account, name in rows}
    waiting = dict(
        db.execute(
            select(Post.account_id, func.count(Post.id))
            .where(Post.status == PostStatus.SCHEDULED)
            .group_by(Post.account_id)
        ).all()
    )
    infos = []
    real = social.real_platforms()
    for platform in Platform:
        account, name = found.get(platform, (None, None))
        if account is None:
            infos.append(
                SocialAccountInfo(platform=platform, can_be_real=platform in real)
            )
            continue
        infos.append(
            SocialAccountInfo(
                platform=platform,
                can_be_real=platform in real,
                version=account.version,
                name=account.name,
                is_mock=account.is_mock,
                is_connected=account.status is AccountStatus.CONNECTED,
                connected_by=name,
                connected_at=account.connected_at,
                scheduled_posts=waiting.get(account.id, 0),
            )
        )
    return infos


@router.get("", response_model=list[SocialAccountInfo], dependencies=[CanView])
def list_accounts(db: Db):
    """All platforms, also those without an account."""
    return _list(db)


# The sign-in at Buffer

SIGN_IN_COOKIE = "buffer_sign_in"
COOKIE_PLACE = {"path": "/api/accounts/buffer", "httponly": True, "samesite": "lax"}


@router.get("/buffer", response_model=SignInStatus)
def buffer_status(account: Viewer, db: Db):
    if settings.social_mode_default == "buffer" and buffer_login.uses_key(
        account.company.id
    ):
        return SignInStatus(state=SignInState.KEY)
    if not buffer_login.is_offered():
        return SignInStatus(state=SignInState.NOT_OFFERED)
    found = db.execute(
        select(BufferConnection, User.full_name).join(
            User, User.id == BufferConnection.signed_in_by_id
        )
    ).one_or_none()
    if found is None:
        return SignInStatus(state=SignInState.SIGNED_OUT)
    row, name = found
    return SignInStatus(
        state=SignInState.ENDED if row.has_ended else SignInState.SIGNED_IN,
        signed_in_by=name,
        signed_in_at=row.signed_in_at,
    )


@router.post("/buffer/sign-in", response_model=SignInPage)
def start_sign_in(account: Connector, response: Response):
    """Gives the address of Buffer's page, where the person signs in and agrees."""
    if buffer_login.uses_key(account.company.id) or not buffer_login.is_offered():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The sign-in at Buffer is not available here."
        )
    try:
        url, secret = buffer_login.start(account.company.id, account.user.id)
    except Problem as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None
    response.set_cookie(
        SIGN_IN_COOKIE,
        secret,
        max_age=vault.MINUTES_TO_SIGN_IN * 60,
        secure=settings.app_env != "development",
        **COOKIE_PLACE,
    )
    return SignInPage(url=url)


@router.get("/buffer/callback")
def finish_sign_in(
    account: Connector,
    request: Request,
    db: Db,
    code: str = "",
    state: str = "",
    error: str = "",
    secret: Annotated[str | None, Cookie(alias=SIGN_IN_COOKIE)] = None,
):
    """Buffer sends the browser here. The page then says how it went."""
    result = "failed"
    if buffer_login.is_offered() and not buffer_login.uses_key(account.company.id):
        try:
            verifier = vault.note_of(
                secret, state, buffer_login.PURPOSE, account.company.id, account.user.id
            )
            if error or not code:
                result = "refused" if error == "access_denied" else "failed"
            else:
                _save_sign_in(db, request, account, buffer_login.exchange(code, verifier))
                result = "done"
        except (vault.Unreadable, buffer_login.SignInEnded, Problem, IntegrityError):
            db.rollback()
    answer = RedirectResponse(
        f"{settings.frontend_url}/accounts?buffer={result}", status.HTTP_303_SEE_OTHER
    )
    answer.delete_cookie(SIGN_IN_COOKIE, **COOKIE_PLACE)
    return answer


def _save_sign_in(db, request, account: Account, tokens: buffer_login.Tokens) -> None:
    db.commit()
    row = buffer_login.locked(db)
    if row is None:
        row = BufferConnection()
        db.add(row)
    buffer_login.keep(row, tokens)
    row.signed_in_by_id = account.user.id
    row.signed_in_at = utc_now()
    audit.record(db, "buffer_signed_in", request, user_id=account.user.id)
    db.commit()


@router.post("/buffer/sign-out", response_model=SignInStatus)
def sign_out(account: Connector, request: Request, db: Db):
    """Forgets the tokens. The accounts of Buffer are disconnected with them."""
    db.commit()
    row = buffer_login.locked(db)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nobody is signed in to Buffer.")
    db.delete(row)
    connected = db.scalars(
        select(SocialAccount)
        .where(
            SocialAccount.is_mock.is_(False),
            SocialAccount.channel_id.not_like(f"{meta.PREFIX}%"),
            SocialAccount.status == AccountStatus.CONNECTED,
        )
        .with_for_update()
    ).all()
    for used in connected:
        used.status = AccountStatus.DISCONNECTED
        _record(db, "account_disconnected", request, account, used)
    audit.record(db, "buffer_signed_out", request, user_id=account.user.id)
    db.commit()
    return buffer_status(account, db)


# The accounts


def _channels(db: CompanySession, platform: Platform, account: Account) -> list:
    try:
        return connections.channels(db, account.company.id, platform)
    except social.NotPosted as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None


@router.get("/{platform}/channels", response_model=list[SocialChannel])
def list_channels(platform: Platform, account: Connector, db: Db):
    """The real accounts to choose from. Empty where accounts are mocks."""
    return _channels(db, platform, account)


def _find_page(db: CompanySession, page_id: str) -> meta.Page:
    """The same Page with its token, which the list of accounts never has."""
    try:
        for page in meta.pages(meta_login.access(db).person):
            if page.channel.id == page_id and not page.channel.problem:
                return page
    except Problem as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None
    raise CHANGED_BY_SOMEONE_ELSE


def _keep_page(db: CompanySession, page: meta.Page) -> None:
    row = meta_login.locked(db)
    if row is None:  # somebody signed out at this moment
        raise CHANGED_BY_SOMEONE_ELSE
    meta_login.keep_page(row, page)


def _lock(
    db: CompanySession, platform: Platform, page: meta.Page | None = None
) -> SocialAccount | None:
    db.commit()
    if page:  # always before the account, so that nobody waits in a circle
        _keep_page(db, page)
    return db.scalar(
        select(SocialAccount)
        .where(SocialAccount.platform == platform)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


@router.post("/{platform}/connect", response_model=list[SocialAccountInfo])
def connect(
    platform: Platform,
    data: SocialAccountConnect,
    account: Connector,
    request: Request,
    db: Db,
):
    """Connects a mock account or one of the real ones, or connects it again.

    A real one may take the place of a mock. What was planned for the mock is not
    posted there: the publisher refuses it, and a person decides.
    """
    try:
        is_mock = social.accounts_are_mock(platform)
    except social.NotPosted as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None
    name, channel_id, page = data.name, None, None
    if is_mock and not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter a name.")
    if not is_mock:
        # Asked again, so that nobody connects an account that is not on the list.
        found = {channel.id: channel for channel in _channels(db, platform, account)}
        chosen = found.get(data.channel_id)
        if chosen is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an account of the list."
            )
        if chosen.problem:
            raise HTTPException(status.HTTP_409_CONFLICT, chosen.problem)
        name, channel_id = chosen.name, chosen.id
        if channel_id.startswith(meta.PREFIX):
            page = _find_page(db, channel_id)
    row = _lock(db, platform, page)
    is_upgrade = row is not None and row.is_mock and not is_mock
    if row and row.status is AccountStatus.CONNECTED and not is_upgrade:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"An account for {NAMES[platform]} is connected already.",
        )
    if row is None:
        row = SocialAccount(platform=platform)
        db.add(row)
    row.name = name
    row.channel_id = channel_id
    row.is_mock = is_mock
    row.status = AccountStatus.CONNECTED
    row.connected_by_id = account.user.id
    row.connected_at = utc_now()
    _record(db, "account_connected", request, account, row)
    try:
        db.commit()
    except IntegrityError:  # somebody else did it at the same moment
        db.rollback()
        raise CHANGED_BY_SOMEONE_ELSE from None
    return _list(db)


@router.post("/{platform}/disconnect", response_model=list[SocialAccountInfo])
def disconnect(
    platform: Platform,
    data: ContentVersion,
    account: Connector,
    request: Request,
    db: Db,
):
    """Always possible, also with scheduled posts: those then fail, and say why."""
    row = _lock(db, platform)
    if row is None or row.status is not AccountStatus.CONNECTED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No account is connected.")
    if row.version != data.version:
        raise CHANGED_BY_SOMEONE_ELSE
    row.status = AccountStatus.DISCONNECTED
    _record(db, "account_disconnected", request, account, row)
    db.commit()
    return _list(db)


def _record(db, action: str, request, account: Account, row: SocialAccount) -> None:
    details = {"name": row.name, "platforms": [row.platform.value]}
    audit.record(db, action, request, user_id=account.user.id, details=details)
