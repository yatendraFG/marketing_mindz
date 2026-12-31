"""The company's list of competitors.

The company filter on every query below is added by the session (tenancy.py),
so another company's competitors are simply "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.auth import Account, Db
from app.models import Company, Competitor
from app.permissions import Permission, require
from app.profile import CHANGED_BY_SOMEONE_ELSE, apply_changes
from app.schemas import CompetitorData, CompetitorInfo, CompetitorUpdate
from app.tenancy import CompanySession

MAX_COMPETITORS = 10

router = APIRouter(prefix="/competitors", tags=["competitors"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Researcher = Annotated[Account, Depends(require(Permission.RUN_RESEARCH))]

SAME_NAME = HTTPException(
    status.HTTP_409_CONFLICT, "A competitor with this name is already in the list."
)


def _find(db: CompanySession, competitor_id: int, version: int) -> Competitor:
    competitor = db.get(Competitor, competitor_id)
    if competitor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competitor not found.")
    if competitor.version != version:
        raise CHANGED_BY_SOMEONE_ELSE
    return competitor


def _save(db: CompanySession, request, account, action: str, name: str) -> None:
    audit.record(
        db, action, request, user_id=account.user.id, details={"name": name}
    )
    try:
        db.commit()
    except IntegrityError:
        raise SAME_NAME from None


@router.get("", response_model=list[CompetitorInfo], dependencies=[CanView])
def list_competitors(db: Db):
    return db.scalars(select(Competitor).order_by(Competitor.id)).all()


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CompetitorInfo)
def add_competitor(data: CompetitorData, account: Researcher, request: Request, db: Db):
    # The company is locked, so that two people cannot pass the limit together.
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )
    if db.scalar(select(func.count(Competitor.id))) >= MAX_COMPETITORS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You can have up to {MAX_COMPETITORS} competitors. Remove one first.",
        )
    competitor = Competitor(**data.model_dump())
    db.add(competitor)
    _save(db, request, account, "competitors_added", data.name)
    return competitor


@router.put("/{competitor_id}", response_model=CompetitorInfo)
def change_competitor(
    competitor_id: int,
    data: CompetitorUpdate,
    account: Researcher,
    request: Request,
    db: Db,
):
    competitor = _find(db, competitor_id, data.version)
    if apply_changes(competitor, data):
        _save(db, request, account, "competitors_changed", data.name)
    return competitor


@router.delete("/{competitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_competitor(
    competitor_id: int, version: int, account: Researcher, request: Request, db: Db
) -> None:
    """Also removes the research about this competitor."""
    competitor = _find(db, competitor_id, version)
    db.delete(competitor)
    _save(db, request, account, "competitors_removed", competitor.name)
