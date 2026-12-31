"""Lets a Company Admin read their own company's audit log."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.auth import Db
from app.models import AuditLog, User
from app.permissions import Permission, require
from app.schemas import AuditEntry

router = APIRouter(prefix="/audit-log", tags=["audit log"])


@router.get(
    "",
    response_model=list[AuditEntry],
    dependencies=[Depends(require(Permission.VIEW_AUDIT_LOG))],
)
def list_entries(
    db: Db,
    before_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """Newest first. For older entries, pass the last ID as before_id."""
    # The company filter is added by the session: see tenancy.py.
    query = (
        select(
            AuditLog.id,
            AuditLog.action,
            AuditLog.details,
            AuditLog.ip_address,
            AuditLog.created_at,
            User.full_name.label("user_name"),
        )
        .outerjoin(User, User.id == AuditLog.user_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(AuditLog.id < before_id)
    return db.execute(query).all()
