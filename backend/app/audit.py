"""The audit log."""

from fastapi import Request

from app.models import AuditLog
from app.tenancy import CompanySession


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def record(
    db: CompanySession,
    action: str,
    request: Request | None = None,
    *,
    user_id: int | None = None,
    details: dict | None = None,
) -> None:
    """Adds an entry, saved together with the change it describes.

    The entry belongs to the company that the session has entered.
    """
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            details=details,
            ip_address=request and client_ip(request),
        )
    )
