"""The company's list of competitors.

The company filter on every query below is added by the session (tenancy.py),
so another company's competitors are simply "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.auth import Account, Db
from app.models import Company, Competitor, CompetitorSection
from app.permissions import Permission, require
from app.profile import CHANGED_BY_SOMEONE_ELSE, apply_changes
from app.schemas import (
    CompetitorData,
    CompetitorInfo,
    CompetitorSectionInfo,
    CompetitorUpdate,
    VersionNumber,
)
from app.tenancy import CompanySession
from app.website import site_of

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
    if competitor.is_sample:
        # Otherwise a real company could end up with the label "Sample".
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This is a sample, not a real company. Remove it, and add the real"
            " competitor.",
        )
    old_site = competitor.website and site_of(competitor.website)
    if apply_changes(competitor, data):
        if old_site and old_site != (data.website and site_of(data.website)):
            # What another website said must not stay.
            db.execute(
                delete(CompetitorSection).where(
                    CompetitorSection.competitor_id == competitor_id
                )
            )
        _save(db, request, account, "competitors_changed", data.name)
    return competitor


@router.post("/{competitor_id}/confirm", response_model=CompetitorInfo)
def confirm_competitor(
    competitor_id: int,
    data: VersionNumber,
    account: Researcher,
    request: Request,
    db: Db,
):
    """Agrees with a suggestion of the AI. To refuse one, remove it."""
    competitor = _find(db, competitor_id, data.version)
    if not competitor.is_confirmed:
        competitor.is_confirmed = True
        _save(db, request, account, "competitors_confirmed", competitor.name)
    return competitor


@router.get(
    "/{competitor_id}/website",
    response_model=list[CompetitorSectionInfo],
    dependencies=[CanView],
)
def list_website_text(
    competitor_id: int,
    db: Db,
    after: int = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """What was read on their website. For more, pass the last position."""
    if db.get(Competitor, competitor_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competitor not found.")
    return db.scalars(
        select(CompetitorSection)
        .where(
            CompetitorSection.competitor_id == competitor_id,
            CompetitorSection.position > after,
        )
        .order_by(CompetitorSection.position)
        .limit(limit)
    ).all()


@router.delete("/{competitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_competitor(
    competitor_id: int, version: int, account: Researcher, request: Request, db: Db
) -> None:
    """Also removes the research about this competitor."""
    competitor = _find(db, competitor_id, version)
    db.delete(competitor)
    _save(db, request, account, "competitors_removed", competitor.name)
