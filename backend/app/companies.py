"""Super Admin: the companies on the platform, without their private data."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app import audit
from app.auth import Account, Db
from app.models import Company
from app.permissions import Permission, require
from app.schemas import CompanyListing, CompanyStatusChange

router = APIRouter(prefix="/companies", tags=["companies"])
SuperAdmin = Annotated[Account, Depends(require(Permission.MANAGE_COMPANIES))]


@router.get("", response_model=list[CompanyListing])
def list_companies(account: SuperAdmin, db: Db):
    return db.scalars(select(Company).order_by(Company.name, Company.id)).all()


@router.patch("/{company_id}", response_model=CompanyListing)
def change_status(
    company_id: int,
    data: CompanyStatusChange,
    account: SuperAdmin,
    request: Request,
    db: Db,
):
    """Suspends a company, which locks out its team at once, or reopens it."""
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found.")
    if company.status is not data.status:
        company.status = data.status
        # A platform entry: it is not part of the company's own log.
        audit.record(
            db,
            "company_status_changed",
            request,
            user_id=account.user.id,
            details={"company_id": company.id, "status": data.status},
        )
        db.commit()
    return company
