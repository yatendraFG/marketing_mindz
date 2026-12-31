"""Your own name, and changing and resetting passwords.

There is no email service, so a reset link is created by a person who knows the user:
the Company Admin for their team, or a command on this PC for a Company Admin.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import delete, select

from app import audit, security
from app.auth import (
    SESSION_COOKIE,
    CurrentAccount,
    Db,
    check_password_with_limit,
    enter_company_of,
)
from app.config import settings
from app.models import LoginAttempt, LoginSession, PasswordReset, User, utc_now
from app.schemas import (
    AccountInfo,
    AccountUpdate,
    ChangePasswordRequest,
    ResetPasswordRequest,
)
from app.tenancy import CompanySession

RESET_LIFETIME = timedelta(hours=24)

router = APIRouter(prefix="/auth", tags=["auth"])


def create_reset_link(
    db: CompanySession, user: User, created_by: User | None
) -> tuple[str, datetime]:
    """Returns a single-use link. Any earlier unused link stops working."""
    db.execute(
        delete(PasswordReset).where(
            PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)
        )
    )
    token = security.new_token()
    expires_at = utc_now() + RESET_LIFETIME
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=security.hash_token(token),
            created_by_id=created_by and created_by.id,
            expires_at=expires_at,
        )
    )
    # After '#' the token stays in the browser and out of server logs.
    return f"{settings.frontend_url}/reset-password#token={token}", expires_at


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(data: ResetPasswordRequest, request: Request, db: Db) -> None:
    """Sets a new password with a link, and signs the user out everywhere."""
    reset = db.scalar(
        select(PasswordReset)
        .where(PasswordReset.token_hash == security.hash_token(data.token))
        .with_for_update()  # the same link cannot be used twice at once
    )
    if reset is None or reset.used_at or reset.expires_at <= utc_now():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This link is not valid any more. Please ask for a new one.",
        )
    user = db.get_one(User, reset.user_id)
    user.password_hash = security.hash_password(data.password)
    reset.used_at = utc_now()
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == user.email))
    enter_company_of(db, user.id)
    audit.record(db, "password_reset", request, user_id=user.id)
    db.commit()


@router.put("/me", response_model=AccountInfo)
def change_name(data: AccountUpdate, account: CurrentAccount, request: Request, db: Db):
    """Changes your own name. The email is the login, so it stays."""
    if account.user.full_name != data.full_name:
        account.user.full_name = data.full_name
        audit.record(db, "name_changed", request, user_id=account.user.id)
        db.commit()
    return account


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: ChangePasswordRequest, account: CurrentAccount, request: Request, db: Db
) -> None:
    """Changes your own password, and signs out your other browsers."""
    user = account.user
    if not check_password_with_limit(
        db, request, user.email, data.current_password, user
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The current password is not correct."
        )
    user.password_hash = security.hash_password(data.new_password)
    this_browser = security.hash_token(request.cookies[SESSION_COOKIE])
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.token_hash != this_browser
        )
    )
    audit.record(db, "password_changed", request, user_id=user.id)
    db.commit()
