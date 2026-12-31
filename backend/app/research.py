"""Asks for market research, and shows what was found.

The worker does the research itself: see research_flow.py. The company filter on
every query below is added by the session (tenancy.py), so another company's
research is simply "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select

from app import audit
from app.auth import Account, Db
from app.models import (
    Company,
    ResearchFinding,
    ResearchKind,
    ResearchRun,
    ResearchStatus,
    User,
)
from app.permissions import Permission, require
from app.profile import missing_info
from app.schemas import (
    FindingChange,
    FindingInfo,
    ResearchDetails,
    ResearchInfo,
)

router = APIRouter(prefix="/research", tags=["research"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Researcher = Annotated[Account, Depends(require(Permission.RUN_RESEARCH))]


def _info(run: ResearchRun, user: User) -> ResearchInfo:
    values = {name: getattr(run, name) for name in ResearchInfo.COLUMNS}
    return ResearchInfo(**values, requested_by=user.full_name)


@router.post(
    "/market", status_code=status.HTTP_202_ACCEPTED, response_model=ResearchInfo
)
def start_market_research(account: Researcher, request: Request, db: Db):
    """Asks the worker for new research. Only one can be busy at a time."""
    # The company is locked, so that two requests cannot start it twice.
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )
    busy = db.scalar(
        select(ResearchRun).where(
            ResearchRun.kind == ResearchKind.MARKET,
            ResearchRun.status.in_([ResearchStatus.WAITING, ResearchStatus.RUNNING]),
        )
    )
    if busy is not None:
        return _info(busy, db.get(User, busy.requested_by_id))
    if missing := missing_info(db).required:
        names = ", ".join(name.replace("_", " ") for name in missing)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Complete the business profile first. Still missing: {names}.",
        )
    run = ResearchRun(kind=ResearchKind.MARKET, requested_by_id=account.user.id)
    db.add(run)
    audit.record(db, "market_research_requested", request, user_id=account.user.id)
    db.commit()
    return _info(run, account.user)


@router.get("/market", response_model=list[ResearchInfo], dependencies=[CanView])
def list_market_research(
    db: Db,
    before_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Newest first. For older ones, pass the last ID as before_id."""
    query = (
        select(ResearchRun, User)
        .join(User, User.id == ResearchRun.requested_by_id)
        .where(ResearchRun.kind == ResearchKind.MARKET)
        .order_by(ResearchRun.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(ResearchRun.id < before_id)
    return [_info(run, user) for run, user in db.execute(query)]


@router.get(
    "/runs/{run_id}", response_model=ResearchDetails, dependencies=[CanView]
)
def get_research(run_id: int, db: Db):
    run = db.get(ResearchRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Research not found.")
    findings = db.scalars(
        select(ResearchFinding)
        .where(ResearchFinding.run_id == run_id)
        .order_by(ResearchFinding.position)
    ).all()
    info = _info(run, db.get(User, run.requested_by_id))
    return ResearchDetails(
        **info.model_dump(),
        findings=[FindingInfo.model_validate(finding) for finding in findings],
    )


@router.patch("/findings/{finding_id}", response_model=FindingInfo)
def switch_finding(
    finding_id: int, data: FindingChange, account: Researcher, request: Request, db: Db
):
    """Switches off a finding that is wrong, so that the strategy ignores it."""
    finding = db.get(ResearchFinding, finding_id)
    if finding is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found.")
    if finding.is_used != data.is_used:
        finding.is_used = data.is_used
        audit.record(
            db,
            "finding_switched_on" if data.is_used else "finding_switched_off",
            request,
            user_id=account.user.id,
            details={"name": finding.title},
        )
        db.commit()
    return finding
