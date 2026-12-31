"""Registration, login and logout."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app import audit, security
from app.config import settings
from app.database import get_db
from app.models import (
    Company,
    CompanyStatus,
    LoginAttempt,
    LoginSession,
    Membership,
    Role,
    User,
    utc_now,
)
from app.schemas import AccountInfo, LoginRequest, RegisterRequest
from app.tenancy import ALL_COMPANIES, CompanySession

SESSION_COOKIE = "marketmind_session"
SESSION_LIFETIME = timedelta(days=7)
MAX_FAILED_LOGINS = 5
LOGIN_WAIT = timedelta(minutes=15)

router = APIRouter(prefix="/auth", tags=["auth"])
Db = Annotated[CompanySession, Depends(get_db)]


@dataclass(frozen=True)
class Account:
    """The signed-in user with their company and role."""

    user: User
    company: Company | None
    role: Role | None


def enter_company_of(db: CompanySession, user_id: int) -> None:
    """Limits the session to the user's company, if they have one."""
    company_id = db.scalar(
        select(Membership.company_id).where(Membership.user_id == user_id),
        execution_options=ALL_COMPANIES,
    )
    if company_id:
        db.enter_company(company_id)


def load_account(db: CompanySession, user: User) -> Account:
    """Finds the user's company, and refuses users who may not enter.

    From here on, the session can only reach that company's data.
    """
    if user.is_super_admin:
        return Account(user, None, None)
    row = db.execute(
        select(Company, Membership.role)
        .join(Membership, Membership.company_id == Company.id)
        .where(Membership.user_id == user.id),
        execution_options=ALL_COMPANIES,
    ).one_or_none()
    if row is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This account does not belong to a company."
        )
    company, role = row
    if company.status is not CompanyStatus.ACTIVE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This company is suspended.")
    db.enter_company(company.id)
    return Account(user, company, role)


def current_account(request: Request, db: Db) -> Account:
    """Identifies the user from the session cookie, on every request."""
    token = request.cookies.get(SESSION_COOKIE)
    user = token and db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(
            LoginSession.token_hash == security.hash_token(token),
            LoginSession.expires_at > utc_now(),
        )
    )
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    return load_account(db, user)


CurrentAccount = Annotated[Account, Depends(current_account)]


def _end_session(db: CompanySession, request: Request) -> int | None:
    """Removes the browser's session, if any, and returns its user ID."""
    token = request.cookies.get(SESSION_COOKIE)
    session = token and db.scalar(
        select(LoginSession).where(
            LoginSession.token_hash == security.hash_token(token)
        )
    )
    if not session:
        return None
    db.delete(session)
    return session.user_id


def start_session(
    db: CompanySession, request: Request, response: Response, user: User
) -> None:
    _end_session(db, request)
    now = utc_now()
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.expires_at <= now
        )
    )
    token = security.new_token()
    db.add(
        LoginSession(
            token_hash=security.hash_token(token),
            user_id=user.id,
            expires_at=now + SESSION_LIFETIME,
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,  # page scripts cannot read it
        samesite="lax",  # not sent with requests made by other websites
        secure=settings.app_env != "development",  # HTTPS only once live
    )


def _wait_until(failures: list[datetime]) -> datetime | None:
    """When login opens again, given the latest failures (newest first)."""
    if len(failures) < MAX_FAILED_LOGINS or failures[0] - failures[-1] > LOGIN_WAIT:
        return None
    return failures[0] + LOGIN_WAIT


def _reserve_attempt(db: CompanySession, request: Request, email: str) -> None:
    """Counts this attempt before the password is checked, so that many
    simultaneous guesses cannot slip past the limit."""
    attempt = LoginAttempt(email=email, ip_address=audit.client_ip(request))
    db.add(attempt)
    db.commit()
    earlier = db.scalars(
        select(LoginAttempt.attempted_at)
        .where(LoginAttempt.email == email, LoginAttempt.id < attempt.id)
        .order_by(LoginAttempt.id.desc())
        .limit(MAX_FAILED_LOGINS)
    ).all()
    wait_until = _wait_until(list(earlier))
    now = utc_now()
    if wait_until and now < wait_until:
        # Attempts made while waiting do not make the wait longer.
        db.delete(attempt)
        db.commit()
        seconds = math.ceil((wait_until - now).total_seconds())
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many wrong passwords. Please try again in 15 minutes.",
            headers={"Retry-After": str(seconds)},
        )


def check_password_with_limit(
    db: CompanySession, request: Request, email: str, password: str, user: User | None
) -> bool:
    """Checks a password, and makes people wait after too many wrong ones."""
    _reserve_attempt(db, request, email)
    if not security.password_matches(password, user and user.password_hash):
        return False
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email))
    db.commit()
    return True


@router.post(
    "/register", status_code=status.HTTP_201_CREATED, response_model=AccountInfo
)
def register(data: RegisterRequest, request: Request, response: Response, db: Db):
    """Creates a company and its first user, who becomes Company Admin."""
    user = User(
        email=data.email,
        full_name=data.full_name,
        password_hash=security.hash_password(data.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists."
        ) from None
    company = Company(name=data.company_name)
    db.add(company)
    db.flush()
    db.enter_company(company.id)
    db.add(Membership(company_id=company.id, user_id=user.id, role=Role.COMPANY_ADMIN))
    audit.record(db, "company_registered", request, user_id=user.id)
    start_session(db, request, response, user)
    db.commit()
    return Account(user, company, Role.COMPANY_ADMIN)


@router.post("/login", response_model=AccountInfo)
def login(data: LoginRequest, request: Request, response: Response, db: Db):
    user = db.scalar(select(User).where(User.email == data.email))
    if not check_password_with_limit(db, request, data.email, data.password, user):
        # Unknown emails are not written down: people sometimes type their
        # password into the email box by mistake.
        if user:
            enter_company_of(db, user.id)
        audit.record(
            db,
            "login_failed",
            request,
            details={"email": user.email} if user else None,
        )
        db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "The email or password is not correct."
        )

    account = load_account(db, user)
    start_session(db, request, response, user)
    audit.record(db, "login", request, user_id=user.id)
    db.commit()
    return account


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Db) -> None:
    user_id = _end_session(db, request)
    if user_id:
        enter_company_of(db, user_id)
        audit.record(db, "logout", request, user_id=user_id)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax")


@router.get("/me", response_model=AccountInfo)
def me(account: CurrentAccount):
    """Tells the React app who is signed in."""
    return account
