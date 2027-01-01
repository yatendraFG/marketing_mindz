"""Asks for a strategy, shows it, and lets people edit, review and approve it.

The worker writes it: see strategy_flow.py. What may follow what is decided in
strategies.py. The company filter on every query is added by the session.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, select

from app import audit, suggested
from app.auth import Account, Db
from app.models import (
    Company,
    ResearchKind,
    ReviewAction,
    Strategy,
    StrategyItem,
    StrategyReview,
    StrategyStatus,
    User,
)
from app.permissions import Permission, require
from app.profile import missing_info
from app.schemas import (
    ReviewInfo,
    StrategyDecision,
    StrategyDetails,
    StrategyInfo,
    StrategyItemInfo,
    StrategyRequest,
    StrategySubmission,
    StrategyUpdate,
    StrategyVersion,
)
from app.strategies import decide, lock, open_for_editing
from app.strategy_flow import NO_RESEARCH, latest_research
from app.tenancy import CompanySession

router = APIRouter(prefix="/strategies", tags=["strategies"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Editor = Annotated[Account, Depends(require(Permission.EDIT_STRATEGIES))]
Reviewer = Annotated[Account, Depends(require(Permission.REVIEW_STRATEGIES))]

BUSY = (StrategyStatus.WAITING, StrategyStatus.WRITING)
FIELDS = (
    "section",
    "title",
    "text",
    "reasoning",
    "top_rank",
    "period",
    *suggested.NAMES,
)


def _info(strategy: Strategy, user: User) -> StrategyInfo:
    values = {name: getattr(strategy, name) for name in StrategyInfo.COLUMNS}
    return StrategyInfo(**values, requested_by=user.full_name)


def _items(db: CompanySession, strategy_id: int) -> list[StrategyItem]:
    return db.scalars(
        select(StrategyItem)
        .where(StrategyItem.strategy_id == strategy_id)
        .order_by(StrategyItem.position)
    ).all()


def _details(db: CompanySession, strategy_id: int) -> StrategyDetails:
    strategy = db.get(Strategy, strategy_id)
    if strategy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strategy not found.")
    reviews = db.execute(
        select(StrategyReview, User.full_name)
        .join(User, User.id == StrategyReview.user_id)
        .where(StrategyReview.strategy_id == strategy_id)
        .order_by(StrategyReview.id)
    )
    return StrategyDetails(
        **_info(strategy, db.get(User, strategy.requested_by_id)).model_dump(),
        summary=strategy.summary,
        items=[StrategyItemInfo.model_validate(i) for i in _items(db, strategy_id)],
        reviews=[
            ReviewInfo(
                action=review.action,
                comment=review.comment,
                version=review.strategy_version,
                user_name=name,
                created_at=review.created_at,
            )
            for review, name in reviews
        ],
    )


def _check_ready(db: CompanySession) -> None:
    """The same checks as in strategy_flow.py, but before anybody has to wait."""
    if missing := missing_info(db).required:
        names = ", ".join(name.replace("_", " ") for name in missing)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Complete the business profile first. Still missing: {names}.",
        )
    if not latest_research(db, ResearchKind.MARKET):
        raise HTTPException(status.HTTP_409_CONFLICT, NO_RESEARCH)


def _busy(db: CompanySession) -> Strategy | None:
    return db.scalar(select(Strategy).where(Strategy.status.in_(BUSY)))


STILL_WRITING = HTTPException(
    status.HTTP_409_CONFLICT,
    "Another strategy is still being written. Please wait for it.",
)


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=StrategyInfo)
def ask_for_strategy(data: StrategyRequest, account: Editor, request: Request, db: Db):
    # Locked, so that two requests cannot both start one.
    db.commit()
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    if busy := _busy(db):
        if busy.based_on_id is None and busy.months == data.months:  # a second click
            return _info(busy, db.get(User, busy.requested_by_id))
        raise STILL_WRITING
    _check_ready(db)
    strategy = Strategy(months=data.months, requested_by_id=account.user.id)
    db.add(strategy)
    audit.record(
        db,
        "strategy_requested",
        request,
        user_id=account.user.id,
        details={"months": data.months},
    )
    db.commit()
    return _info(strategy, account.user)


@router.get("", response_model=list[StrategyInfo], dependencies=[CanView])
def list_strategies(
    db: Db,
    before_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Newest first. For older ones, pass the last ID as before_id."""
    query = (
        select(Strategy, User)
        .join(User, User.id == Strategy.requested_by_id)
        .order_by(Strategy.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(Strategy.id < before_id)
    return [_info(strategy, user) for strategy, user in db.execute(query)]


@router.get(
    "/{strategy_id}", response_model=StrategyDetails, dependencies=[CanView]
)
def get_strategy(strategy_id: int, db: Db):
    return _details(db, strategy_id)


@router.put("/{strategy_id}", response_model=StrategyDetails)
def edit_strategy(
    strategy_id: int, data: StrategyUpdate, account: Editor, request: Request, db: Db
):
    """Saves the whole text. The answer has another ID when an approved strategy
    was edited, because the changes are then in a copy.
    """
    old = lock(db, strategy_id, data.version)
    old_items = _items(db, strategy_id)
    evidence = {item.id: item.evidence for item in old_items}
    if any(item.id is not None and item.id not in evidence for item in data.items):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "An item does not belong to this strategy. Reload the page.",
        )

    def content(items):
        return [[getattr(item, name) for name in ("id", *FIELDS)] for item in items]

    if (old.title, old.summary, content(old_items)) == (
        data.title,
        data.summary,
        content(data.items),
    ):
        return _details(db, strategy_id)  # nothing to change, so nothing to approve

    strategy = open_for_editing(db, strategy_id, data.version, account.user.id)
    strategy.title = data.title
    strategy.summary = data.summary
    db.execute(delete(StrategyItem).where(StrategyItem.strategy_id == strategy.id))
    # Evidence comes from what is saved, never from the request. An item that a
    # person has added has none.
    db.add_all(
        StrategyItem(
            strategy_id=strategy.id,
            position=position,
            evidence=evidence.get(item.id, []),
            **{name: getattr(item, name) for name in FIELDS},
        )
        for position, item in enumerate(data.items, 1)
    )
    audit.record(
        db,
        "strategy_edited",
        request,
        user_id=account.user.id,
        details={"name": strategy.title},
    )
    db.commit()
    return _details(db, strategy.id)


@router.post("/{strategy_id}/submit", response_model=StrategyDetails)
def submit_strategy(
    strategy_id: int,
    data: StrategySubmission,
    account: Editor,
    request: Request,
    db: Db,
):
    """Sends it for review."""
    decide(
        db,
        request,
        strategy_id,
        data.version,
        ReviewAction.SUBMITTED,
        account.user.id,
        data.comment,
    )
    return _details(db, strategy_id)


@router.post("/{strategy_id}/decision", response_model=StrategyDetails)
def decide_strategy(
    strategy_id: int,
    data: StrategyDecision,
    account: Reviewer,
    request: Request,
    db: Db,
):
    """Approves it, rejects it, or asks for changes."""
    decide(
        db,
        request,
        strategy_id,
        data.version,
        ReviewAction(data.action),
        account.user.id,
        data.comment,
    )
    return _details(db, strategy_id)


@router.post(
    "/{strategy_id}/new-version",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=StrategyInfo,
)
def ask_for_new_version(
    strategy_id: int, data: StrategyVersion, account: Editor, request: Request, db: Db
):
    """Lets the AI write a new version, from the request for changes."""
    old = lock(db, strategy_id, data.version)
    if old.status is not StrategyStatus.REVISION_REQUESTED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The AI can only write a new version after a request for changes.",
        )
    if _busy(db):
        raise STILL_WRITING
    _check_ready(db)
    strategy = Strategy(
        months=old.months, based_on_id=old.id, requested_by_id=account.user.id
    )
    db.add(strategy)
    audit.record(
        db,
        "strategy_new_version_requested",
        request,
        user_id=account.user.id,
        details={"name": old.title},
    )
    db.commit()
    return _info(strategy, account.user)
