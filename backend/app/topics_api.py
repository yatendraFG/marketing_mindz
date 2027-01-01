"""Asks for topics, shows them by date, and lets people add, edit and approve them.

The worker writes them: see topic_flow.py. What may follow what is decided in
topics.py. The company filter on every query is added by the session.
"""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select

from app import audit, ideas, planning, suggested
from app.auth import Account, Db
from app.models import (
    Company,
    ResearchStatus,
    ReviewAction,
    Topic,
    TopicPlan,
    TopicReview,
    User,
)
from app.permissions import Permission, require
from app.profile import missing_info
from app.schemas import (
    PlanningInfo,
    ReviewInfo,
    TopicAdd,
    TopicDecision,
    TopicDetails,
    TopicInfo,
    TopicPlanInfo,
    TopicPlanRequest,
    TopicUpdate,
    TopicVersion,
)
from app.strategies import approved_strategy
from app.tenancy import CompanySession
from app.topics import ask_ai_to_rewrite, decide, open_for_editing

router = APIRouter(prefix="/topics", tags=["topics"])
CanView = Depends(require(Permission.VIEW_INTELLIGENCE))
Editor = Annotated[Account, Depends(require(Permission.EDIT_TOPICS))]
Reviewer = Annotated[Account, Depends(require(Permission.REVIEW_TOPICS))]

FIELDS = (
    "planned_on",
    "planned_time",
    "kind",
    "title",
    "text",
    "reasoning",
    *suggested.NAMES,
)
LONGEST_VIEW = timedelta(days=62)
NO_STRATEGY = HTTPException(
    status.HTTP_409_CONFLICT,
    "Approve a strategy first. Topics are based on the approved strategy.",
)


def _infos(db: CompanySession, topics: list[Topic]) -> list[TopicInfo]:
    current = approved_strategy(db)
    ids = {topic.added_by_id for topic in topics}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())
    return [
        TopicInfo(
            **{name: getattr(topic, name) for name in TopicInfo.COLUMNS},
            added_by=names.get(topic.added_by_id),
            # A post that was made at once has no strategy, so it is never outdated.
            from_current_strategy=topic.strategy_id is None
            or (bool(current) and current.id == topic.strategy_id),
        )
        for topic in topics
    ]


def _details(db: CompanySession, topic_id: int) -> TopicDetails:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    reviews = db.execute(
        select(TopicReview, User.full_name)
        .join(User, User.id == TopicReview.user_id)
        .where(TopicReview.topic_id == topic_id)
        .order_by(TopicReview.id)
    )
    [info] = _infos(db, [topic])
    return TopicDetails(
        **info.model_dump(),
        reviews=[
            ReviewInfo(
                action=review.action,
                comment=review.comment,
                version=review.topic_version,
                user_name=name,
                created_at=review.created_at,
            )
            for review, name in reviews
        ],
    )


def _plan_info(plan: TopicPlan, user: User) -> TopicPlanInfo:
    values = {name: getattr(plan, name) for name in TopicPlanInfo.COLUMNS}
    return TopicPlanInfo(**values, requested_by=user.full_name)


def _months(today: date) -> list[date]:
    """This month, unless today is its last day, and the next one."""
    this = today.replace(day=1)
    months = [this, planning.next_month(this)]
    return months if (today + timedelta(days=1)).month == today.month else months[1:]


def check_period(start: date, end: date) -> None:
    if not start <= end <= start + LONGEST_VIEW:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at most two months."
        )


def _check_day(db: CompanySession, day: date) -> None:
    today = planning.company_today(db)
    if not today <= day <= today + timedelta(days=366):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose a day from today until one year ahead.",
        )


# Planning a month


@router.get("/planning", response_model=PlanningInfo, dependencies=[CanView])
def planning_choices(db: Db):
    """What can be planned now, where the company is."""
    today = planning.company_today(db)
    strategy = approved_strategy(db)
    return PlanningInfo(
        today=today,
        months=_months(today),
        strategy_id=strategy and strategy.id,
        strategy_title=strategy and strategy.title,
    )


@router.post(
    "/plans", status_code=status.HTTP_202_ACCEPTED, response_model=TopicPlanInfo
)
def ask_for_topics(data: TopicPlanRequest, account: Editor, request: Request, db: Db):
    # Locked, so that two requests cannot both start.
    db.commit()
    db.execute(select(Company.id).where(Company.id == db.company_id).with_for_update())
    busy = db.scalar(
        select(TopicPlan).where(
            TopicPlan.status.in_([ResearchStatus.WAITING, ResearchStatus.RUNNING])
        )
    )
    if busy is not None:
        if (busy.month, busy.per_week) == (data.month, data.per_week):  # second click
            return _plan_info(busy, db.get(User, busy.requested_by_id))
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Other topics are still being written. Please wait for them.",
        )
    if missing := missing_info(db).required:
        names = ", ".join(name.replace("_", " ") for name in missing)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Complete the business profile first. Still missing: {names}.",
        )
    strategy = approved_strategy(db)
    if strategy is None:
        raise NO_STRATEGY
    today = planning.company_today(db)
    if data.month not in _months(today):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Topics can be planned for the current or the next month.",
        )
    if not planning.open_weeks(db, data.month, today, data.per_week):
        raise HTTPException(status.HTTP_409_CONFLICT, planning.MONTH_IS_FULL)
    plan = TopicPlan(
        month=data.month,
        per_week=data.per_week,
        strategy_id=strategy.id,
        requested_by_id=account.user.id,
    )
    db.add(plan)
    audit.record(
        db,
        "topics_requested",
        request,
        user_id=account.user.id,
        details={"month": data.month.isoformat()[:7], "per_week": data.per_week},
    )
    db.commit()
    return _plan_info(plan, account.user)


@router.get("/plans", response_model=list[TopicPlanInfo], dependencies=[CanView])
def list_plans(db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """Newest first."""
    rows = db.execute(
        select(TopicPlan, User)
        .join(User, User.id == TopicPlan.requested_by_id)
        .order_by(TopicPlan.id.desc())
        .limit(limit)
    )
    return [_plan_info(plan, user) for plan, user in rows]


# Topics


@router.get("", response_model=list[TopicInfo], dependencies=[CanView])
def list_topics(db: Db, start: date, end: date):
    """All topics from start to end, both included: a month or a week."""
    check_period(start, end)
    topics = db.scalars(
        select(Topic)
        .where(Topic.planned_on >= start, Topic.planned_on <= end)
        .order_by(Topic.planned_on, Topic.id)
    ).all()
    return _infos(db, topics)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=TopicDetails)
def add_topic(data: TopicAdd, account: Editor, request: Request, db: Db):
    """A topic by a person. It needs approval like all others."""
    strategy = approved_strategy(db)
    if strategy is None:
        raise NO_STRATEGY
    _check_day(db, data.planned_on)
    topic = Topic(
        **{name: getattr(data, name) for name in FIELDS},
        evidence=ideas.evidence_of(db, data),
        added_by_id=account.user.id,
        strategy_id=strategy.id,
        is_sample=False,
    )
    db.add(topic)
    audit.record(
        db,
        "topic_added",
        request,
        user_id=account.user.id,
        details={"name": topic.title},
    )
    db.commit()
    return _details(db, topic.id)


@router.post("/decision", response_model=list[TopicInfo])
def decide_topics(data: TopicDecision, account: Reviewer, request: Request, db: Db):
    """Approves one or several topics, or rejects one, or asks for changes to one."""
    topics = decide(
        db,
        request,
        {topic.id: topic.version for topic in data.topics},
        ReviewAction(data.action),
        account.user.id,
        data.comment,
    )
    return _infos(db, topics)


@router.get("/{topic_id}", response_model=TopicDetails, dependencies=[CanView])
def get_topic(topic_id: int, db: Db):
    return _details(db, topic_id)


@router.put("/{topic_id}", response_model=TopicDetails)
def edit_topic(
    topic_id: int, data: TopicUpdate, account: Editor, request: Request, db: Db
):
    """After a change the topic is in review again. Its evidence stays."""
    values = {name: getattr(data, name) for name in FIELDS}
    before = db.get(Topic, topic_id)
    if before is not None and before.version == data.version:
        if all(getattr(before, name) == value for name, value in values.items()):
            return _details(db, topic_id)  # nothing changed, so nothing to approve
        if before.planned_on != data.planned_on:
            _check_day(db, data.planned_on)
    topic = open_for_editing(db, topic_id, data.version)
    for name, value in values.items():
        setattr(topic, name, value)
    audit.record(
        db,
        "topic_edited",
        request,
        user_id=account.user.id,
        details={"name": topic.title},
    )
    db.commit()
    return _details(db, topic_id)


@router.post(
    "/{topic_id}/rewrite",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=TopicDetails,
)
def rewrite_topic(
    topic_id: int, data: TopicVersion, account: Editor, request: Request, db: Db
):
    """Lets the AI write it again, after a request for changes."""
    ask_ai_to_rewrite(db, request, topic_id, data.version, account.user.id)
    return _details(db, topic_id)
