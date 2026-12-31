"""Joining a company with an invitation link."""

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit, security
from app.auth import (
    Account,
    Db,
    check_password_with_limit,
    start_session,
)
from app.models import (
    Company,
    CompanyStatus,
    Invitation,
    Membership,
    User,
    utc_now,
)
from app.schemas import (
    AcceptInvitation,
    AccountInfo,
    InvitationDetails,
    InvitationToken,
)
from app.tenancy import ALL_COMPANIES, CompanySession

router = APIRouter(prefix="/auth", tags=["auth"])

ALREADY_TAKEN = HTTPException(
    status.HTTP_409_CONFLICT,
    "This account is already in use elsewhere, so it cannot join this company.",
)


def _open_invitation(db: CompanySession, token: str) -> tuple[Invitation, Company]:
    """Finds a valid invitation, and limits the session to its company."""
    row = db.execute(
        select(Invitation, Company)
        .join(Company, Company.id == Invitation.company_id)
        .where(Invitation.token_hash == security.hash_token(token))
        .with_for_update(of=Invitation),  # one link cannot be used twice at once
        # Read again even if already loaded: someone may have just used it.
        execution_options=ALL_COMPANIES | {"populate_existing": True},
    ).one_or_none()
    if (
        row is None
        or row.Invitation.accepted_at
        or row.Invitation.expires_at <= utc_now()
        or row.Company.status is not CompanyStatus.ACTIVE
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This invitation is not valid any more. Please ask for a new one.",
        )
    db.enter_company(row.Company.id)
    return row.Invitation, row.Company


@router.post("/invitation", response_model=InvitationDetails)
def show_invitation(data: InvitationToken, db: Db):
    """Tells the invited person what they are joining."""
    invitation, company = _open_invitation(db, data.token)
    has_account = db.scalar(select(User.id).where(User.email == invitation.email))
    return InvitationDetails(
        company_name=company.name,
        email=invitation.email,
        role=invitation.role,
        has_account=has_account is not None,
    )


@router.post(
    "/accept-invitation",
    status_code=status.HTTP_201_CREATED,
    response_model=AccountInfo,
)
def accept_invitation(
    data: AcceptInvitation, request: Request, response: Response, db: Db
):
    """Joins the company. People who left a company use their old password."""
    invitation, company = _open_invitation(db, data.token)
    email = invitation.email
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        if data.full_name is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Please enter your name."
            )
        user = User(
            email=email,
            full_name=data.full_name,
            password_hash=security.hash_password(data.password),
        )
        db.add(user)
    else:
        # Counting the attempt ends the transaction, so the link is checked again.
        if not check_password_with_limit(db, request, email, data.password, user):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "You already have an account. Please enter its password.",
            )
        invitation, company = _open_invitation(db, data.token)
    if user.is_super_admin:
        raise ALREADY_TAKEN
    try:
        db.flush()
        db.add(Membership(user_id=user.id, role=invitation.role))
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ALREADY_TAKEN from None
    invitation.accepted_at = utc_now()
    audit.record(
        db,
        "invitation_accepted",
        request,
        user_id=user.id,
        details={"role": invitation.role},
    )
    start_session(db, request, response, user)
    db.commit()
    return Account(user, company, invitation.role)
