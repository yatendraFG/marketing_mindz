"""Writes the audit log."""

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def record(
    db: Session,
    request: Request,
    action: str,
    *,
    company_id: int | None = None,
    user_id: int | None = None,
    details: dict | None = None,
) -> None:
    """Adds an entry. It is saved together with the change it describes."""
    db.add(
        AuditLog(
            company_id=company_id,
            user_id=user_id,
            action=action,
            details=details,
            ip_address=client_ip(request),
        )
    )
