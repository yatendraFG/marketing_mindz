"""One overview of everything in the company, for the home page.

Only counts and short lists of what the other pages show in full.
"""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app import planning
from app.approved import approved_contents
from app.auth import Account, Db
from app.models import (
    AccountStatus,
    Competitor,
    Content,
    ContentStatus,
    Document,
    Post,
    PostStatus,
    ResearchFinding,
    ResearchKind,
    ResearchRun,
    ResearchStatus,
    SocialAccount,
    Strategy,
    StrategyStatus,
    Topic,
    TopicStatus,
    utc_now,
)
from app.permissions import Permission, permissions_of, require
from app.posts_api import POSTS, post_infos
from app.schemas import DashboardInfo, LastResearch, StrategyInUse, ToDecide
from app.tenancy import CompanySession

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
Reader = Annotated[Account, Depends(require(Permission.VIEW_COMPANY))]
SHORT_LIST = 5
RECENT_DAYS = 30


def _count(db: CompanySession, column, *conditions) -> int:
    return db.scalar(select(func.count(column)).where(*conditions))


def _by_status(db: CompanySession, model, *conditions) -> dict[str, int]:
    query = select(model.status, func.count(model.id)).where(*conditions)
    return {str(name): n for name, n in db.execute(query.group_by(model.status))}


def _to_decide(db: CompanySession, account: Account) -> list[ToDecide]:
    """What waits for a person. Only what this role may decide about."""
    allowed = permissions_of(account)
    found = []

    def add(permission: Permission, kind: str, count: int, day: date | None = None):
        if permission in allowed and count:
            found.append(ToDecide(kind=kind, count=count, day=day))

    P = Permission
    for status in (PostStatus.FAILED, PostStatus.MISSED):
        count = _count(db, Post.id, Post.status == status)
        add(P.PUBLISH, f"posts_{status}", count)
    for status in ("in_review", "revision_requested"):
        count = _count(db, Strategy.id, Strategy.status == StrategyStatus(status))
        add(P.REVIEW_STRATEGIES, f"strategies_{status}", count)
        # These pages show one month, so the first day says which one to open.
        first = func.min(Topic.planned_on)
        count, day = db.execute(
            select(func.count(Topic.id), first).where(
                Topic.status == TopicStatus(status)
            )
        ).one()
        add(P.REVIEW_TOPICS, f"topics_{status}", count, day)
        count, day = db.execute(
            select(func.count(Content.id), first)
            .join(Topic, Topic.id == Content.topic_id)
            .where(Content.status == ContentStatus(status))
        ).one()
        add(P.REVIEW_CONTENT, f"contents_{status}", count, day)
    suggested = _count(db, Competitor.id, Competitor.is_confirmed.is_(False))
    add(P.RUN_RESEARCH, "competitors_suggested", suggested)
    return found


def _last_market_research(db: CompanySession) -> LastResearch | None:
    run = db.scalar(
        select(ResearchRun)
        .where(
            ResearchRun.kind == ResearchKind.MARKET,
            ResearchRun.status == ResearchStatus.READY,
        )
        .order_by(ResearchRun.finished_at.desc(), ResearchRun.id.desc())
        .limit(1)
    )
    if run is None:
        return None
    used = (ResearchFinding.run_id == run.id, ResearchFinding.is_used)
    return LastResearch(
        finished_at=run.finished_at,
        is_sample=bool(run.is_sample),
        findings=_count(db, ResearchFinding.id, *used),
    )


@router.get("", response_model=DashboardInfo)
def dashboard(account: Reader, db: Db):
    month = planning.company_today(db).replace(day=1)
    strategy = db.scalar(
        select(Strategy).where(Strategy.status == StrategyStatus.APPROVED)
    )
    since = utc_now() - timedelta(days=RECENT_DAYS)
    published = (Post.status == PostStatus.PUBLISHED, Post.published_at >= since)
    has_post = select(Post.content_id).where(Post.is_active)
    without_post = db.scalars(approved_contents().where(Content.id.not_in(has_post)))
    upcoming = POSTS.where(Post.status == PostStatus.SCHEDULED)
    history = POSTS.where(Post.status == PostStatus.PUBLISHED)
    return DashboardInfo(
        to_decide=_to_decide(db, account),
        documents=_by_status(db, Document),
        market=_last_market_research(db),
        competitors=_count(db, Competitor.id, Competitor.is_confirmed),
        strategy=strategy
        and StrategyInUse(
            id=strategy.id, title=strategy.title, is_sample=bool(strategy.is_sample)
        ),
        month=month,
        topics=_by_status(
            db,
            Topic,
            Topic.planned_on >= month,
            Topic.planned_on < planning.next_month(month),
        ),
        contents_to_schedule=len(without_post.all()),
        accounts=_count(
            db, SocialAccount.id, SocialAccount.status == AccountStatus.CONNECTED
        ),
        scheduled=_count(db, Post.id, Post.status == PostStatus.SCHEDULED),
        published=_count(db, Post.id, *published, Post.is_mock.is_(False)),
        published_mock=_count(db, Post.id, *published, Post.is_mock),
        next_posts=post_infos(
            db, upcoming.order_by(Post.scheduled_at, Post.id).limit(SHORT_LIST)
        ),
        last_posts=post_infos(
            db,
            history.order_by(Post.published_at.desc(), Post.id.desc()).limit(SHORT_LIST),
        ),
    )
