"""Gets the numbers of real posts for the analytics. The worker runs this.

Buffer asks the platforms once a day, and stops 30 days after a post. Facebook
itself also renews most of them once a day. So we ask twice a day, for 31 days.
Numbers are never made up: without an answer there are none.
"""

import logging
from datetime import timedelta

from sqlalchemy import Engine, or_, select

from app import connections, social
from app.models import Post, PostMetric, PostStatus, utc_now
from app.tenancy import ALL_COMPANIES, CompanySession

DAYS = 31
BETWEEN_CHECKS = timedelta(hours=12)
AT_ONCE = 20

logger = logging.getLogger("worker")


def _next(engine: Engine) -> tuple[int, dict[str, int]] | None:
    """A company, and its posts that are due: their external and our own IDs."""
    now = utc_now()
    due = (
        Post.status == PostStatus.PUBLISHED,
        Post.is_mock.is_(False),
        Post.external_id.is_not(None),
        Post.published_at > now - timedelta(days=DAYS),
        or_(
            Post.numbers_checked_at.is_(None),
            Post.numbers_checked_at <= now - BETWEEN_CHECKS,
        ),
    )
    with CompanySession(engine) as db:
        company_id = db.scalar(
            select(Post.company_id).where(*due).limit(1), execution_options=ALL_COMPANIES
        )
        if company_id is None:
            return None
        db.enter_company(company_id)
        rows = db.execute(
            select(Post.external_id, Post.id).where(*due).order_by(Post.id).limit(AT_ONCE)
        )
        return company_id, {external_id: post_id for external_id, post_id in rows}


def update(engine: Engine) -> None:
    if not social.real_platforms():
        return
    while found := _next(engine):
        company_id, ids = found
        access = connections.for_worker(lambda: CompanySession(engine), company_id)
        numbers = {}
        for group in social.groups(list(ids)):
            try:
                numbers |= social.numbers(group, access)
            except Exception as error:
                # Tried again in 12 hours. The posts themselves are not affected.
                logger.warning("No numbers of posts: %s", type(error).__name__)
        with CompanySession(engine) as db:
            db.enter_company(company_id)
            posts = db.scalars(
                select(Post).where(Post.id.in_(ids.values())).with_for_update()
            )
            for post in posts:
                post.numbers_checked_at = utc_now()
                if post.external_id in numbers:
                    _save(db, post.id, numbers[post.external_id])
            db.commit()


def _save(db: CompanySession, post_id: int, numbers) -> None:
    old = {
        row.metric: row
        for row in db.scalars(select(PostMetric).where(PostMetric.post_id == post_id))
    }
    for metric, value in numbers.values.items():
        row = old.get(metric)
        if row is None:
            row = PostMetric(post_id=post_id, metric=metric)
            db.add(row)
        row.value, row.measured_at = value, numbers.measured_at
