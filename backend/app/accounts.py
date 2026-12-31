"""The company's accounts on social platforms: one for each platform.

In mock mode nobody signs in anywhere, and the account does not exist. Real
accounts are connected with the platform's own sign-in page (OAuth), in Stage
12. MarketMind never asks for the password of an account.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import audit, social
from app.auth import Account, Db
from app.models import (
    AccountStatus,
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
from app.schemas import SocialAccountConnect, SocialAccountInfo, ContentVersion
from app.tenancy import CompanySession

router = APIRouter(prefix="/accounts", tags=["social accounts"])
CanView = Depends(require(Permission.VIEW_COMPANY))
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
    for platform in Platform:
        account, name = found.get(platform, (None, None))
        if account is None:
            infos.append(SocialAccountInfo(platform=platform))
            continue
        infos.append(
            SocialAccountInfo(
                platform=platform,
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


def _lock(db: CompanySession, platform: Platform) -> SocialAccount | None:
    db.commit()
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
    """Connects a mock account, or connects it again."""
    try:
        is_mock = social.accounts_are_mock()
    except social.NotPosted as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None
    row = _lock(db, platform)
    if row is not None and row.status is AccountStatus.CONNECTED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"An account for {NAMES[platform]} is connected already.",
        )
    if row is None:
        row = SocialAccount(platform=platform)
        db.add(row)
    row.name = data.name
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
