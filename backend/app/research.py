"""Asks for research about the market and competitors, and shows what was found.

The worker does the research itself: see research_flow.py. The company filter on
every query below is added by the session (tenancy.py), so another company's
research is simply "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app import audit
from app.auth import Account, Db
from app.competitors import MAX_COMPETITORS
from app.models import (
    Company,
    Competitor,
    ResearchFinding,
    ResearchKind,
    ResearchPeriod,
    ResearchRun,
    ResearchStatus,
    User,
)
from app.permissions import Permission, require
from app.profile import missing_info
from app.schemas import (
    FindingChange,
    FindingInfo,
    MarketResearchRequest,
    ResearchDetails,
    ResearchInfo,
)
from app.tenancy import CompanySession

router = APIRouter(prefix="/research", tags=["research"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Researcher = Annotated[Account, Depends(require(Permission.RUN_RESEARCH))]


def _info(run: ResearchRun, user: User) -> ResearchInfo:
    values = {name: getattr(run, name) for name in ResearchInfo.COLUMNS}
    return ResearchInfo(**values, requested_by=user.full_name)


def _lock_company(db: CompanySession, account: Account) -> None:
    """So that two requests cannot start the same research twice."""
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )


def _start(
    db: CompanySession,
    request: Request,
    account: Account,
    kind: ResearchKind,
    action: str,
    competitor: Competitor | None = None,
    period: ResearchPeriod | None = None,
) -> ResearchInfo:
    """Asks the worker, unless the same research is already waiting or running."""
    competitor_id = competitor.id if competitor else None
    busy = db.scalar(
        select(ResearchRun).where(
            ResearchRun.kind == kind,
            ResearchRun.competitor_id == competitor_id,
            ResearchRun.status.in_([ResearchStatus.WAITING, ResearchStatus.RUNNING]),
        )
    )
    if busy is not None and busy.period != period:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Research about the {busy.period} is not finished yet. Please wait for it.",
        )
    if busy is not None:
        return _info(busy, db.get(User, busy.requested_by_id))
    if missing := missing_info(db).required:
        names = ", ".join(name.replace("_", " ") for name in missing)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Complete the business profile first. Still missing: {names}.",
        )
    run = ResearchRun(
        kind=kind,
        competitor_id=competitor_id,
        period=period,
        requested_by_id=account.user.id,
    )
    db.add(run)
    audit.record(
        db,
        action,
        request,
        user_id=account.user.id,
        details={"name": competitor.name}
        if competitor
        else {"period": period}
        if period
        else None,
    )
    db.commit()
    return _info(run, account.user)


def _list(
    db: CompanySession,
    kind: ResearchKind,
    before_id: int | None,
    limit: int,
    competitor_id: int | None = None,
) -> list[ResearchInfo]:
    query = (
        select(ResearchRun, User)
        .join(User, User.id == ResearchRun.requested_by_id)
        .where(ResearchRun.kind == kind, ResearchRun.competitor_id == competitor_id)
        .order_by(ResearchRun.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(ResearchRun.id < before_id)
    return [_info(run, user) for run, user in db.execute(query)]


def _competitor(db: CompanySession, competitor_id: int) -> Competitor:
    competitor = db.get(Competitor, competitor_id)
    if competitor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competitor not found.")
    return competitor


# Lists are newest first. For older research, pass the last ID as before_id.
Limit = Annotated[int, Query(ge=1, le=100)]


@router.post(
    "/market", status_code=status.HTTP_202_ACCEPTED, response_model=ResearchInfo
)
def start_market_research(
    data: MarketResearchRequest, account: Researcher, request: Request, db: Db
):
    _lock_company(db, account)
    return _start(
        db,
        request,
        account,
        ResearchKind.MARKET,
        "market_research_requested",
        period=data.period,
    )


@router.get("/market", response_model=list[ResearchInfo], dependencies=[CanView])
def list_market_research(db: Db, before_id: int | None = None, limit: Limit = 20):
    return _list(db, ResearchKind.MARKET, before_id, limit)


@router.post(
    "/suggestions", status_code=status.HTTP_202_ACCEPTED, response_model=ResearchInfo
)
def suggest_competitors(account: Researcher, request: Request, db: Db):
    """The suggestions appear in the list of competitors, not confirmed yet."""
    _lock_company(db, account)
    if db.scalar(select(func.count(Competitor.id))) >= MAX_COMPETITORS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You already have {MAX_COMPETITORS} competitors. Remove one first.",
        )
    return _start(
        db,
        request,
        account,
        ResearchKind.SUGGESTIONS,
        "competitor_suggestions_requested",
    )


@router.get("/suggestions", response_model=list[ResearchInfo], dependencies=[CanView])
def list_suggestion_runs(db: Db, before_id: int | None = None, limit: Limit = 20):
    return _list(db, ResearchKind.SUGGESTIONS, before_id, limit)


@router.post(
    "/competitors/{competitor_id}",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ResearchInfo,
)
def start_competitor_research(
    competitor_id: int, account: Researcher, request: Request, db: Db
):
    """Also reads the competitor's website, or reads it again."""
    _lock_company(db, account)
    competitor = _competitor(db, competitor_id)
    if not competitor.is_confirmed:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Confirm this suggested competitor first."
        )
    return _start(
        db,
        request,
        account,
        ResearchKind.COMPETITOR,
        "competitor_research_requested",
        competitor,
    )


@router.get(
    "/competitors/{competitor_id}",
    response_model=list[ResearchInfo],
    dependencies=[CanView],
)
def list_competitor_research(
    competitor_id: int, db: Db, before_id: int | None = None, limit: Limit = 20
):
    _competitor(db, competitor_id)
    return _list(db, ResearchKind.COMPETITOR, before_id, limit, competitor_id)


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
