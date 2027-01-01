"""Schedules, publishes, cancels and lists posts, and shows the calendar.

What may follow what is decided in publishing.py, and the worker does the
posting: see publisher.py. Times that people type and read are in the company's
time zone. The company filter on every query is added by the session.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import Select, select

from app import publishing
from app.auth import Account, Db
from app.models import (
    Content,
    ContentStatus,
    Post,
    PostStatus,
    SocialAccount,
    Topic,
    TopicStatus,
    User,
)
from app.permissions import Permission, require
from app.planning import company_zone
from app.platforms import RULES, posted_text
from app.schemas import (
    CalendarItem,
    CalendarState,
    ContentVersion,
    PostByHand,
    PostFile,
    PostInfo,
    PostRequest,
)
from app.tenancy import CompanySession
from app.topics_api import check_period

router = APIRouter(tags=["publishing"])
CanView = Depends(require(Permission.VIEW_COMPANY))
Publisher = Annotated[Account, Depends(require(Permission.PUBLISH))]

GROUPS = {
    "attention": (PostStatus.FAILED, PostStatus.MISSED),
    "upcoming": (PostStatus.SCHEDULED, PostStatus.PUBLISHING),
    "history": (PostStatus.PUBLISHED, PostStatus.CANCELLED),
}

POSTS = (
    select(Post, Content.platform, Topic, SocialAccount.name, User.full_name)
    .join(Content, Content.id == Post.content_id)
    .join(Topic, Topic.id == Content.topic_id)
    .join(SocialAccount, SocialAccount.id == Post.account_id)
    .join(User, User.id == Post.requested_by_id)
)


def _local(moment: datetime, zone: ZoneInfo) -> datetime:
    return moment.astimezone(zone).replace(tzinfo=None)


def post_infos(db: CompanySession, query: Select) -> list[PostInfo]:
    """query is POSTS, with conditions."""
    zone = company_zone(db)
    return [
        PostInfo(
            **{name: getattr(post, name) for name in PostInfo.COLUMNS},
            topic_id=topic.id,
            topic_title=topic.title,
            platform=platform,
            account_name=account_name,
            requested_by=person,
            local_time=_local(post.scheduled_at, zone),
            published_local=post.published_at and _local(post.published_at, zone),
        )
        for post, platform, topic, account_name, person in db.execute(query)
    ]


def active_posts(db: CompanySession, content_ids: list[int]) -> dict[int, PostInfo]:
    """For each content its post, unless that was cancelled."""
    query = POSTS.where(Post.content_id.in_(content_ids), Post.is_active)
    return {post.content_id: post for post in post_infos(db, query)}


def _one(db: CompanySession, post_id: int) -> PostInfo:
    [info] = post_infos(db, POSTS.where(Post.id == post_id))
    return info


def moment_of(db: CompanySession, local: datetime | None) -> datetime | None:
    if local is None:
        return None
    zone = company_zone(db)
    moment = local.replace(tzinfo=zone).astimezone(UTC)
    if _local(moment, zone) != local:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This time does not exist, because the clock changes then.",
        )
    return moment


@router.get("/posts", response_model=list[PostInfo], dependencies=[CanView])
def list_posts(db: Db, group: Literal["attention", "upcoming", "history"]):
    """At most 100. The history begins with the newest, the others with the oldest."""
    order = (Post.scheduled_at, Post.id)
    if group == "history":
        order = (Post.scheduled_at.desc(), Post.id.desc())
    query = POSTS.where(Post.status.in_(GROUPS[group])).order_by(*order).limit(100)
    return post_infos(db, query)


@router.post(
    "/contents/{content_id}/post",
    status_code=status.HTTP_201_CREATED,
    response_model=PostInfo,
)
def schedule_post(
    content_id: int, data: PostRequest, account: Publisher, request: Request, db: Db
):
    """Without a time, the worker posts it at its next check."""
    post = publishing.schedule(
        db, request, content_id, data.version, moment_of(db, data.at), account.user.id
    )
    return _one(db, post.id)


@router.put("/posts/{post_id}", response_model=PostInfo)
def reschedule_post(
    post_id: int, data: PostRequest, account: Publisher, request: Request, db: Db
):
    """Another time. After a failure this is also how to try again."""
    publishing.reschedule(
        db, request, post_id, data.version, moment_of(db, data.at), account.user.id
    )
    return _one(db, post_id)


@router.post("/posts/{post_id}/cancel", response_model=PostInfo)
def cancel_post(
    post_id: int, data: ContentVersion, account: Publisher, request: Request, db: Db
):
    publishing.cancel(db, request, post_id, data.version, account.user.id)
    return _one(db, post_id)


@router.get("/posts/{post_id}/by-hand", response_model=PostByHand)
def show_for_posting_by_hand(post_id: int, account: Publisher, db: Db):
    """The text to copy, and the files. Changes nothing."""
    post, content, files = publishing.by_hand(db, post_id)
    return PostByHand(
        version=post.version,
        title=content.title if RULES[content.platform].title_limit else None,
        text=posted_text(content.platform, content),
        files=[PostFile(id=file.id, name=file.name) for file in files],
    )


@router.post("/posts/{post_id}/by-hand", response_model=PostInfo)
def say_posted_by_hand(
    post_id: int, data: ContentVersion, account: Publisher, request: Request, db: Db
):
    publishing.posted_by_hand(db, request, post_id, data.version, account.user.id)
    return _one(db, post_id)


@router.post("/posts/{post_id}/not-by-hand", response_model=PostInfo)
def take_back_posted_by_hand(
    post_id: int, data: ContentVersion, account: Publisher, request: Request, db: Db
):
    publishing.not_posted_by_hand(db, request, post_id, data.version, account.user.id)
    return _one(db, post_id)


# Calendar

STATE_OF_POST = {
    PostStatus.SCHEDULED: CalendarState.SCHEDULED,
    PostStatus.PUBLISHING: CalendarState.SCHEDULED,
    PostStatus.PUBLISHED: CalendarState.PUBLISHED,
    PostStatus.FAILED: CalendarState.ATTENTION,
    PostStatus.MISSED: CalendarState.ATTENTION,
}


def _state(topic: Topic, content: Content | None) -> CalendarState:
    if content is None:
        rejected = topic.status is TopicStatus.REJECTED
        return CalendarState.REJECTED if rejected else CalendarState.PLANNED
    if content.status is ContentStatus.REJECTED:
        return CalendarState.REJECTED
    if content.status is ContentStatus.IN_REVIEW:
        return CalendarState.IN_REVIEW
    if (
        content.status is ContentStatus.APPROVED
        and topic.status is TopicStatus.APPROVED
        and content.topic_version == topic.version
    ):
        return CalendarState.APPROVED
    return CalendarState.PLANNED


@router.get("/calendar", response_model=list[CalendarItem], dependencies=[CanView])
def calendar(db: Db, start: date, end: date):
    """Everything from start to end, both included.

    What has a post is on the day of that post. Everything else is on the day
    that its topic is planned for.
    """
    check_period(start, end)
    zone = company_zone(db)
    rows = db.execute(
        select(Topic, Content)
        .outerjoin(Content, Content.topic_id == Topic.id)
        .outerjoin(Post, (Post.content_id == Content.id) & Post.is_active)
        .where(Topic.planned_on >= start, Topic.planned_on <= end, Post.id.is_(None))
        .order_by(Topic.id, Content.id)
    )
    items = [
        CalendarItem(
            day=topic.planned_on,
            time=None,
            topic_id=topic.id,
            title=topic.title,
            platform=content and content.platform,
            state=_state(topic, content),
            is_sample=bool(content.is_sample if content else topic.is_sample),
            is_mock=False,
        )
        for topic, content in rows
    ]
    first = datetime.combine(start, time(), zone).astimezone(UTC)
    last = datetime.combine(end + timedelta(days=1), time(), zone).astimezone(UTC)
    in_time = (Post.scheduled_at >= first, Post.scheduled_at < last)
    for post in post_infos(db, POSTS.where(Post.is_active, *in_time)):
        items.append(
            CalendarItem(
                day=post.local_time.date(),
                time=post.local_time.time().replace(second=0, microsecond=0),
                topic_id=post.topic_id,
                title=post.topic_title,
                platform=post.platform,
                state=STATE_OF_POST[post.status],
                is_sample=False,
                is_mock=post.is_mock,
                post=post,
            )
        )
    return sorted(items, key=lambda item: (item.day, item.time or time()))
