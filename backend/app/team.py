"""The company's team: members, roles and invitations."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select

from app import audit, security
from app.auth import Account, Db
from app.config import settings
from app.models import Invitation, LoginSession, Membership, Role, User, utc_now
from app.passwords import create_reset_link
from app.permissions import ROLE_PERMISSIONS, Permission, require
from app.schemas import (
    InvitationInfo,
    InviteRequest,
    RoleChange,
    SingleUseLink,
    TeamMember,
)
from app.tenancy import CompanySession

INVITATION_LIFETIME = timedelta(hours=48)

router = APIRouter(prefix="/team", tags=["team"])
Admin = Annotated[Account, Depends(require(Permission.MANAGE_COMPANY))]

# The company filter on every query below is added by the session (tenancy.py),
# so people from other companies are simply "not found".
NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Team member not found.")


@router.get("", response_model=list[TeamMember])
def list_members(account: Admin, db: Db):
    return db.execute(
        select(User.id, User.full_name, User.email, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .order_by(User.full_name, User.id)
    ).all()


@router.get("/roles", response_model=dict[Role, list[Permission]])
def list_roles(account: Admin):
    """What each role may do. The roles themselves are fixed."""
    return ROLE_PERMISSIONS


@router.get("/invitations", response_model=list[InvitationInfo])
def list_invitations(account: Admin, db: Db):
    """Invitations that can still be accepted."""
    return db.scalars(
        select(Invitation)
        .where(Invitation.accepted_at.is_(None), Invitation.expires_at > utc_now())
        .order_by(Invitation.id.desc())
    ).all()


@router.post(
    "/invitations", status_code=status.HTTP_201_CREATED, response_model=SingleUseLink
)
def invite(data: InviteRequest, account: Admin, request: Request, db: Db):
    """Creates a link that the admin sends to the new team member."""
    already_member = db.scalar(
        select(User.id)
        .join(Membership, Membership.user_id == User.id)
        .where(User.email == data.email)
    )
    if already_member:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This person is already in your team."
        )
    # A new invitation replaces an earlier one for the same person.
    db.execute(
        delete(Invitation).where(
            Invitation.email == data.email, Invitation.accepted_at.is_(None)
        )
    )
    token = security.new_token()
    expires_at = utc_now() + INVITATION_LIFETIME
    db.add(
        Invitation(
            email=data.email,
            role=data.role,
            token_hash=security.hash_token(token),
            invited_by_id=account.user.id,
            expires_at=expires_at,
        )
    )
    audit.record(
        db,
        "member_invited",
        request,
        user_id=account.user.id,
        details={"email": data.email, "role": data.role},
    )
    db.commit()
    # After '#' the token stays in the browser and out of server logs.
    return SingleUseLink(
        url=f"{settings.frontend_url}/accept-invitation#token={token}",
        expires_at=expires_at,
    )


@router.delete(
    "/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT
)
def cancel_invitation(
    invitation_id: int, account: Admin, request: Request, db: Db
) -> None:
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id, Invitation.accepted_at.is_(None)
        )
    )
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")
    db.delete(invitation)
    audit.record(
        db,
        "invitation_cancelled",
        request,
        user_id=account.user.id,
        details={"email": invitation.email},
    )
    db.commit()


def _member_for_change(
    db: CompanySession, account: Account, user_id: int, *, stays_admin: bool
) -> tuple[Membership, User]:
    """Finds a member to change, and protects the last Company Admin.

    The team is locked and read again, so that two admins who remove each
    other at the same moment cannot leave the company without an admin.
    """
    team = db.scalars(
        select(Membership)
        .order_by(Membership.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    admins = {m.user_id for m in team if m.role is Role.COMPANY_ADMIN}
    if account.user.id not in admins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this.")
    member = next((m for m in team if m.user_id == user_id), None)
    if member is None:
        raise NOT_FOUND
    if admins == {user_id} and not stays_admin:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This is the only Company Admin. Make someone else an admin first.",
        )
    return member, db.get_one(User, user_id)


@router.patch("/{user_id}", response_model=TeamMember)
def change_role(
    user_id: int, data: RoleChange, account: Admin, request: Request, db: Db
):
    member, user = _member_for_change(
        db, account, user_id, stays_admin=data.role is Role.COMPANY_ADMIN
    )
    if member.role is not data.role:
        audit.record(
            db,
            "role_changed",
            request,
            user_id=account.user.id,
            details={"email": user.email, "from": member.role, "to": data.role},
        )
        member.role = data.role
    db.commit()
    return TeamMember(
        id=user.id, full_name=user.full_name, email=user.email, role=member.role
    )


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: int, account: Admin, request: Request, db: Db) -> None:
    """Ends access at once. The account stays, so the audit log keeps its names."""
    member, user = _member_for_change(db, account, user_id, stays_admin=False)
    db.delete(member)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    audit.record(
        db,
        "member_removed",
        request,
        user_id=account.user.id,
        details={"email": user.email, "role": member.role},
    )
    db.commit()


@router.post(
    "/{user_id}/reset-link",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleUseLink,
)
def reset_link(user_id: int, account: Admin, request: Request, db: Db):
    """Creates a link for a team member who forgot their password."""
    row = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id)
    ).one_or_none()
    if row is None:
        raise NOT_FOUND
    user, role = row
    if role is Role.COMPANY_ADMIN:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A Company Admin's password can only be reset on the server PC.",
        )
    url, expires_at = create_reset_link(db, user, created_by=account.user)
    audit.record(
        db,
        "reset_link_created",
        request,
        user_id=account.user.id,
        details={"email": user.email},
    )
    db.commit()
    return SingleUseLink(url=url, expires_at=expires_at)
