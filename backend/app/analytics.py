"""Performance numbers of published posts. Only real ones, and never invented.

A mock post was never on a platform, so it has no numbers. A number that is not
known is empty (None), which is something else than 0. Real numbers are stored in
post_metrics. Stage 12 fills that table, when real platforms are connected.
"""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BeforeValidator
from sqlalchemy import case, func, or_, select

from app.auth import Db
from app.models import (
    AccountStatus,
    Content,
    Metric,
    Platform,
    Post,
    PostMetric,
    PostStatus,
    SocialAccount,
    utc_now,
)
from app.permissions import Permission, require
from app.posts_api import POSTS, post_infos
from app.schemas import AnalyticsInfo, PlatformNumbers, PostNumbers, StatusCount
from app.tenancy import CompanySession

router = APIRouter(prefix="/analytics", tags=["analytics"])
CanView = Depends(require(Permission.VIEW_COMPANY))
MAX_POSTS = 100
# A web address contains text, so the number is made from it first.
Days = Annotated[Literal[30, 90, 365], BeforeValidator(int)]

M = Metric
# What the official APIs offer for one post, checked on 2027-01-01: see
# docs/PLATFORM_CAPABILITIES.md. Everything else is shown as "not offered".
OFFERED = {
    Platform.LINKEDIN: {M.VIEWS, M.LIKES, M.COMMENTS, M.SHARES, M.CLICKS},
    Platform.INSTAGRAM: {M.VIEWS, M.LIKES, M.COMMENTS, M.SHARES, M.SAVES},
    Platform.FACEBOOK: {M.VIEWS, M.LIKES, M.COMMENTS, M.SHARES, M.CLICKS},
    Platform.X: set(Metric),
    Platform.YOUTUBE: {M.VIEWS, M.LIKES, M.COMMENTS, M.SHARES},
    Platform.PINTEREST: {M.VIEWS, M.LIKES, M.COMMENTS, M.SAVES, M.CLICKS},
}


STATUSES = (
    PostStatus.SCHEDULED,  # also those that are being published right now
    PostStatus.PUBLISHED,
    PostStatus.FAILED,
    PostStatus.MISSED,
    PostStatus.CANCELLED,
)


def _statuses(db: CompanySession, since: datetime) -> list[StatusCount]:
    """How many posts are in each state: everything planned, and what was due since."""
    planned = Post.status.in_([PostStatus.SCHEDULED, PostStatus.PUBLISHING])
    due = case(
        (Post.status == PostStatus.PUBLISHED, Post.published_at),
        else_=Post.scheduled_at,
    )
    counts = dict.fromkeys(((s, mock) for s in STATUSES for mock in (True, False)), 0)
    for state, is_mock, number in db.execute(
        select(Post.status, Post.is_mock, func.count(Post.id))
        .where(or_(planned, due >= since))
        .group_by(Post.status, Post.is_mock)
    ):
        state = PostStatus.SCHEDULED if state is PostStatus.PUBLISHING else state
        counts[state, bool(is_mock)] += number
    return [
        StatusCount(status=s, real=counts[s, False], mock=counts[s, True])
        for s in STATUSES
    ]


@router.get("", response_model=AnalyticsInfo, dependencies=[CanView])
def analytics(db: Db, days: Days = 30):
    """What was published in the last days, and how it did as far as that is known."""
    since = utc_now() - timedelta(days=days)
    recent = (Post.status == PostStatus.PUBLISHED, Post.published_at >= since)
    is_real = Post.is_mock.is_(False)
    counts = {
        platform: (int(real), int(mock))
        for platform, real, mock in db.execute(
            select(
                Content.platform,
                func.sum(case((is_real, 1), else_=0)),
                func.sum(case((is_real, 0), else_=1)),
            )
            .join(Post, Post.content_id == Content.id)
            .where(*recent)
            .group_by(Content.platform)
        )
    }
    sums = {
        (platform, metric): (int(total), posts)
        for platform, metric, total, posts in db.execute(
            select(
                Content.platform,
                PostMetric.metric,
                func.sum(PostMetric.value),
                func.count(PostMetric.id),
            )
            .join(Post, Post.id == PostMetric.post_id)
            .join(Content, Content.id == Post.content_id)
            .where(*recent, is_real)
            .group_by(Content.platform, PostMetric.metric)
        )
    }
    accounts = {account.platform: account for account in db.scalars(select(SocialAccount))}
    platforms = []
    for platform in Platform:
        account = accounts.get(platform)
        real, mock = counts.get(platform, (0, 0))
        found = {m: sums[platform, m] for m in Metric if (platform, m) in sums}
        platforms.append(
            PlatformNumbers(
                platform=platform,
                is_connected=bool(
                    account and account.status is AccountStatus.CONNECTED
                ),
                is_mock=bool(account and account.is_mock),
                posts=real,
                mock_posts=mock,
                # The totals can be about fewer posts than were published.
                measured_posts=max((posts for _, posts in found.values()), default=0),
                numbers={m: total for m, (total, _) in found.items()},
                not_offered=[m for m in Metric if m not in OFFERED[platform]],
            )
        )
    newest = POSTS.where(*recent).order_by(Post.published_at.desc(), Post.id.desc())
    posts = post_infos(db, newest.limit(MAX_POSTS))
    measured: dict[int, list[PostMetric]] = {}
    real_ids = [post.id for post in posts if not post.is_mock]
    for row in db.scalars(select(PostMetric).where(PostMetric.post_id.in_(real_ids))):
        measured.setdefault(row.post_id, []).append(row)
    return AnalyticsInfo(
        days=days,
        statuses=_statuses(db, since),
        platforms=platforms,
        posts=[
            PostNumbers(
                post=post,
                numbers={row.metric: row.value for row in measured.get(post.id, [])},
                measured_at=max(
                    (row.measured_at for row in measured.get(post.id, [])),
                    default=None,
                ),
            )
            for post in posts
        ],
    )
