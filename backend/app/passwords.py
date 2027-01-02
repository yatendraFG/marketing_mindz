"""Your own name, and changing and resetting passwords.

A reset link is sent by email when that is set up (mailer.py). It is never shown to the
person who asked, because anyone can type any email. Without email, a person who knows
the user makes the link: the Company Admin for their team, or a command on this PC.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from sqlalchemy import delete, func, select, update

from app import audit, mailer, security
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
    ForgotPasswordInfo,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from app.tenancy import CompanySession

RESET_LIFETIME = timedelta(hours=24)
EMAIL_LIFETIME = timedelta(hours=1)
# Anyone can ask for an email to anyone, so there are limits.
EMAIL_PAUSE = timedelta(minutes=5)
EMAILS_A_DAY = 5  # for one person
ALL_EMAILS_A_DAY = 100  # for everyone together

EMAIL_TEXT = """Hello,

Someone asked for a new password for your MarketMind account.
Open this link to choose one. It works once, for one hour:

{url}

If it was not you, ignore this email. Your password stays the same.
"""

router = APIRouter(prefix="/auth", tags=["auth"])


def create_reset_link(
    db: CompanySession,
    user: User,
    created_by: User | None,
    lifetime: timedelta = RESET_LIFETIME,
) -> tuple[str, datetime]:
    """Returns a single-use link. Any earlier unused link stops working."""
    now = utc_now()
    # The rows stay, because the limits for emails count them.
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.expires_at > now)
        .values(expires_at=now)
    )
    token = security.new_token()
    expires_at = now + lifetime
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


@router.get("/forgot-password", response_model=ForgotPasswordInfo)
def how_to_reset():
    return {"by_email": mailer.is_connected()}


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
def forgot_password(
    data: ForgotPasswordRequest, request: Request, db: Db, after: BackgroundTasks
) -> None:
    """Emails a link. The answer never tells whether the email has an account."""
    if not mailer.is_connected():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Emails are not set up yet."
        )
    user = db.scalar(select(User).where(User.email == data.email).with_for_update())
    if user is None or not _may_email(db, user):
        return
    url, _ = create_reset_link(db, user, created_by=None, lifetime=EMAIL_LIFETIME)
    enter_company_of(db, user.id)
    audit.record(
        db, "reset_link_created", request, details={"email": user.email, "by": "email"}
    )
    db.commit()
    # After the answer, so that its speed tells nothing either.
    after.add_task(
        mailer.send,
        user.email,
        "Your new MarketMind password",
        EMAIL_TEXT.format(url=url),
    )


def _may_email(db: CompanySession, user: User) -> bool:
    now = utc_now()
    links = select(func.count(PasswordReset.id)).where(
        PasswordReset.created_by_id.is_(None),
        PasswordReset.created_at > now - timedelta(days=1),
    )
    own = links.where(PasswordReset.user_id == user.id)
    return (
        db.scalar(own.where(PasswordReset.created_at > now - EMAIL_PAUSE)) == 0
        and db.scalar(own) < EMAILS_A_DAY
        and db.scalar(links) < ALL_EMAILS_A_DAY
    )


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
