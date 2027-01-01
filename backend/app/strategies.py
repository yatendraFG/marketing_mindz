"""The rules for approving a marketing strategy.

    draft -> in review -> approved, rejected, or back with a request for changes

- Only people decide. Nothing that the worker runs may call decide().
- A company has at most one approved strategy. Approving a new one replaces it.
- Editing an approved strategy makes a copy, and that copy needs a new approval.
  Until then, the approved one stays in use.
- Rejected and replaced strategies are closed.
"""

from fastapi import HTTPException, Request, status
from sqlalchemy import select

from app import audit, suggested
from app.config import settings
from app.models import (
    Company,
    ReviewAction,
    Strategy,
    StrategyItem,
    StrategyReview,
    StrategyStatus,
    utc_now,
)
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.tenancy import CompanySession

S = StrategyStatus
# What each decision needs, and where it leads.
DECISIONS = {
    ReviewAction.SUBMITTED: ({S.DRAFT, S.REVISION_REQUESTED}, S.IN_REVIEW),
    ReviewAction.APPROVED: ({S.IN_REVIEW}, S.APPROVED),
    ReviewAction.REJECTED: ({S.IN_REVIEW}, S.REJECTED),
    ReviewAction.REVISION_REQUESTED: ({S.IN_REVIEW}, S.REVISION_REQUESTED),
}
NAMES = {
    S.WAITING: "still waiting to be written",
    S.WRITING: "still being written",
    S.FAILED: "not finished",
    S.DRAFT: "a draft that is not in review",
    S.IN_REVIEW: "already in review",
    S.REVISION_REQUESTED: "waiting for changes",
    S.REJECTED: "rejected, and therefore closed",
    S.APPROVED: "already approved",
    S.REPLACED: "replaced by a newer one, and therefore closed",
}


def approved_strategy(db: CompanySession) -> Strategy | None:
    """The one that topics may be made from. Once the real AI is connected,
    a sample does not count any more, even when it was approved.
    """
    query = select(Strategy).where(Strategy.status == S.APPROVED)
    if settings.ai_mode != "mock":
        query = query.where(Strategy.is_sample.is_(False))
    return db.scalar(query)


def lock(db: CompanySession, strategy_id: int, version: int) -> Strategy:
    """The strategy as it is now. Others have to wait until we are finished.

    The company is locked first, so that two people cannot approve two different
    strategies at the same moment.
    """
    db.commit()
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    strategy = db.scalar(
        select(Strategy)
        .where(Strategy.id == strategy_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if strategy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Strategy not found.")
    if strategy.version != version:
        raise CHANGED_BY_SOMEONE_ELSE
    being_rewritten = db.scalar(
        select(Strategy.id)
        .where(
            Strategy.based_on_id == strategy_id,
            Strategy.status.in_([S.WAITING, S.WRITING]),
        )
        .limit(1)
    )
    if being_rewritten is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The AI is writing a new version of this strategy. Please wait for it.",
        )
    return strategy


def _refuse(strategy: Strategy) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        f"This is not possible, because the strategy is {NAMES[strategy.status]}.",
    )


def decide(
    db: CompanySession,
    request: Request,
    strategy_id: int,
    version: int,
    action: ReviewAction,
    user_id: int,
    comment: str | None = None,
) -> Strategy:
    """Saves what a person decided about exactly this version."""
    comment = (comment or "").strip() or None
    if action is ReviewAction.REVISION_REQUESTED and comment is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Please write what should change."
        )
    strategy = lock(db, strategy_id, version)
    allowed, result = DECISIONS[action]
    if strategy.status not in allowed:
        raise _refuse(strategy)
    if action is ReviewAction.APPROVED:
        # Asks for the status itself: a sample must be replaced as well.
        for old in db.scalars(select(Strategy).where(Strategy.status == S.APPROVED)):
            old.status = S.REPLACED
    strategy.status = result
    db.add(
        StrategyReview(
            strategy_id=strategy.id,
            strategy_version=version,
            action=action,
            comment=comment,
            user_id=user_id,
        )
    )
    # The comment itself stays out of the audit log.
    audit.record(
        db,
        f"strategy_{action.value}",
        request,
        user_id=user_id,
        details={"name": strategy.title},
    )
    db.commit()
    return strategy


def open_for_editing(
    db: CompanySession, strategy_id: int, version: int, user_id: int
) -> Strategy:
    """Returns the strategy that may be changed. The caller changes and commits it.

    This is a copy when the strategy is approved. One that is in review becomes a
    draft again, because nobody may approve something else than they have read.
    """
    strategy = lock(db, strategy_id, version)
    if strategy.status is S.APPROVED:
        return _copy(db, strategy, user_id)
    if strategy.status not in (S.DRAFT, S.REVISION_REQUESTED, S.IN_REVIEW):
        raise _refuse(strategy)
    if strategy.status is S.IN_REVIEW:
        strategy.status = S.DRAFT
    strategy.changed_at = utc_now()
    return strategy


def _copy(db: CompanySession, strategy: Strategy, user_id: int) -> Strategy:
    open_copy = db.scalar(
        select(Strategy.id).where(
            Strategy.based_on_id == strategy.id,
            Strategy.status.in_([S.DRAFT, S.IN_REVIEW, S.REVISION_REQUESTED]),
        )
    )
    if open_copy is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Somebody is already working on a new version of this strategy.",
        )
    copy = Strategy(
        months=strategy.months,
        status=S.DRAFT,
        title=strategy.title,
        summary=strategy.summary,
        gaps=strategy.gaps,
        model=strategy.model,
        is_sample=strategy.is_sample,
        based_on_id=strategy.id,
        requested_by_id=user_id,
    )
    db.add(copy)
    db.flush()
    items = db.scalars(
        select(StrategyItem)
        .where(StrategyItem.strategy_id == strategy.id)
        .order_by(StrategyItem.position)
    ).all()
    db.add_all(
        StrategyItem(
            strategy_id=copy.id,
            position=item.position,
            section=item.section,
            title=item.title,
            text=item.text,
            reasoning=item.reasoning,
            evidence=item.evidence,
            top_rank=item.top_rank,
            period=item.period,
            **suggested.values_of(item),
        )
        for item in items
    )
    db.flush()
    return copy
