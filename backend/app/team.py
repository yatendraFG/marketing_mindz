"""The company's team."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app import audit
from app.auth import Account, Db
from app.models import Membership, Role, User
from app.passwords import create_reset_link
from app.permissions import Permission, require
from app.schemas import ResetLink

router = APIRouter(prefix="/team", tags=["team"])
Admin = Annotated[Account, Depends(require(Permission.MANAGE_COMPANY))]


@router.post(
    "/{user_id}/reset-link",
    status_code=status.HTTP_201_CREATED,
    response_model=ResetLink,
)
def reset_link(user_id: int, account: Admin, request: Request, db: Db):
    """Creates a link for a team member who forgot their password."""
    row = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team member not found.")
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
    return ResetLink(url=url, expires_at=expires_at)
