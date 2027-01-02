"""Signing in at Facebook, for the company's own Page. See meta_login.py."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit, meta, meta_login, vault
from app.auth import Account, Db
from app.config import settings
from app.models import (
    AccountStatus,
    MetaConnection,
    Platform,
    SocialAccount,
    User,
)
from app.permissions import Permission, require
from app.provider import Problem
from app.schemas import MetaStatus, SignInPage, SignInState
from app.tenancy import CompanySession

router = APIRouter(prefix="/accounts/meta", tags=["social accounts"])
CanView = Depends(require(Permission.VIEW_COMPANY))
Connector = Annotated[Account, Depends(require(Permission.CONNECT_ACCOUNTS))]

COOKIE = "meta_sign_in"
COOKIE_PLACE = {"path": "/api/accounts/meta", "httponly": True, "samesite": "lax"}


@router.get("", response_model=MetaStatus, dependencies=[CanView])
def read_status(db: Db):
    if not meta_login.is_offered():
        return MetaStatus(state=SignInState.NOT_OFFERED)
    found = db.execute(
        select(MetaConnection, User.full_name).join(
            User, User.id == MetaConnection.signed_in_by_id
        )
    ).one_or_none()
    about = {"is_live": settings.meta_app_is_live}
    if found is None:
        return MetaStatus(state=SignInState.SIGNED_OUT, **about)
    row, name = found
    return MetaStatus(
        state=SignInState.ENDED if row.has_ended else SignInState.SIGNED_IN,
        signed_in_by=name,
        signed_in_at=row.signed_in_at,
        **about,
    )


@router.post("/sign-in", response_model=SignInPage)
def start_sign_in(account: Connector, response: Response):
    """Gives the address of Facebook's page, where the person signs in and agrees."""
    if not meta_login.is_offered():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Connecting Facebook is not available here."
        )
    try:
        url, secret = meta_login.start(account.company.id, account.user.id)
    except Problem as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, str(problem)) from None
    response.set_cookie(
        COOKIE,
        secret,
        max_age=vault.MINUTES_TO_SIGN_IN * 60,
        secure=settings.app_env != "development",
        **COOKIE_PLACE,
    )
    return SignInPage(url=url)


@router.get("/callback")
def finish_sign_in(
    account: Connector,
    request: Request,
    db: Db,
    code: str = "",
    state: str = "",
    error: str = "",
    secret: Annotated[str | None, Cookie(alias=COOKIE)] = None,
):
    """Facebook sends the browser here. The page then says how it went."""
    result = "failed"
    if meta_login.is_offered():
        try:
            vault.note_of(
                secret, state, meta_login.PURPOSE, account.company.id, account.user.id
            )
            if error or not code:
                result = "refused" if error == "access_denied" else "failed"
            else:
                result = _finish(db, request, account, code)
        except (vault.Unreadable, Problem, IntegrityError):
            db.rollback()
    answer = RedirectResponse(
        f"{settings.frontend_url}/accounts?facebook={result}", status.HTTP_303_SEE_OTHER
    )
    answer.delete_cookie(COOKIE, **COOKIE_PLACE)
    return answer


def _finish(db: CompanySession, request: Request, account: Account, code: str) -> str:
    db.commit()  # so that nothing is locked while Facebook is asked
    token = meta.exchange(code, meta_login.redirect_url())
    if not meta.has_permissions(token):
        return "incomplete"
    found = {page.channel.id: page for page in meta.pages(token)}
    row = meta_login.save(db, account.user.id, token)
    page = found.get(row.page_id) if row.page_id else None
    if page and not page.channel.problem:
        meta_login.keep_page(row, page)
    else:  # another person, who may not post on the Page of before
        _forget_page(db, request, account, row)
    audit.record(db, "facebook_signed_in", request, user_id=account.user.id)
    db.commit()
    return "done"


def _forget_page(
    db: CompanySession, request: Request, account: Account, row: MetaConnection
) -> None:
    row.page_id = row.page_token = None
    row.has_ended = False
    used = db.scalar(
        select(SocialAccount)
        .where(
            SocialAccount.platform == Platform.FACEBOOK,
            SocialAccount.channel_id.startswith(meta.PREFIX),
            SocialAccount.status == AccountStatus.CONNECTED,
        )
        .with_for_update()
    )
    if used:
        used.status = AccountStatus.DISCONNECTED
        audit.record(
            db,
            "account_disconnected",
            request,
            user_id=account.user.id,
            details={"name": used.name, "platforms": [used.platform.value]},
        )


@router.post("/sign-out", response_model=MetaStatus)
def sign_out(account: Connector, request: Request, db: Db):
    """Forgets the tokens. The Page is disconnected with them."""
    db.commit()
    row = meta_login.locked(db)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Facebook is not connected.")
    _forget_page(db, request, account, row)
    db.delete(row)
    audit.record(db, "facebook_signed_out", request, user_id=account.user.id)
    db.commit()
    return read_status(db)
