"""What people decide about posting. The worker does it: see publisher.py.

    scheduled -> publishing -> published, or failed
    scheduled -> missed, when the worker was not running in time
    scheduled, missed, failed -> cancelled, or scheduled again by a person

- Only approved content can be scheduled: exactly the version on the screen.
- There is one post for each content, unless it was cancelled. So nothing is
  posted twice.
- "Publish now" is the same as scheduling it for this moment.
"""

from datetime import datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.approved import approved_contents
from app.models import (
    AccountStatus,
    Content,
    Platform,
    Post,
    PostStatus,
    SocialAccount,
    Topic,
    utc_now,
)
from app.platforms import NAMES as PLATFORM_NAMES
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.tenancy import CompanySession

S = PostStatus
MAX_DAYS_AHEAD = 366
NAMES = {
    S.SCHEDULED: "scheduled already",
    S.PUBLISHING: "being published",
    S.PUBLISHED: "published already",
    S.FAILED: "waiting for your decision, because posting did not work",
    S.MISSED: "waiting for your decision, because its time was missed",
    S.CANCELLED: "cancelled",
}
WAITING = {S.SCHEDULED, S.FAILED, S.MISSED}


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail)


def time_of(at: datetime | None) -> datetime:
    now = utc_now()
    if at is None:
        return now
    if at <= now:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a time in the future."
        )
    if at > now + timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a time within one year."
        )
    return at


def _approved(db: CompanySession, content_id: int, version: int | None) -> Content:
    """The content, locked, so that nobody edits it until we are finished."""
    db.commit()
    found = db.get(Content, content_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    # Always the topic first, as in contents.py, so nobody waits in a circle.
    db.scalar(select(Topic.id).where(Topic.id == found.topic_id).with_for_update())
    content = db.scalar(
        approved_contents()
        .where(Content.id == content_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if content is None:
        raise _conflict("Only approved content can be published. Approve it first.")
    if version is not None and content.version != version:
        raise CHANGED_BY_SOMEONE_ELSE
    return content


def _account(db: CompanySession, platform: Platform) -> SocialAccount:
    account = db.scalar(
        select(SocialAccount).where(
            SocialAccount.platform == platform,
            SocialAccount.status == AccountStatus.CONNECTED,
        )
    )
    if account is None:
        name = PLATFORM_NAMES[platform]
        raise _conflict(f"Connect an account for {name} first.")
    return account


def _record(db, request, action: str, user_id: int, content: Content) -> None:
    title = db.scalar(select(Topic.title).where(Topic.id == content.topic_id))
    details = {"name": title, "platforms": [content.platform.value]}
    audit.record(db, action, request, user_id=user_id, details=details)


def add_post(
    db: CompanySession,
    request: Request,
    content: Content,
    at: datetime | None,
    time: datetime,
    user_id: int,
) -> Post:
    """The post for approved content. The caller commits it."""
    account = _account(db, content.platform)
    post = Post(
        content_id=content.id,
        content_version=content.version,
        account_id=account.id,
        is_mock=account.is_mock,
        channel_id=account.channel_id,
        scheduled_at=time,
        requested_by_id=user_id,
    )
    action = "post_requested" if at is None else "post_scheduled"
    _record(db, request, action, user_id, content)
    db.add(post)  # last, so that only the commit can find a second post
    return post


def schedule(
    db: CompanySession,
    request: Request,
    content_id: int,
    version: int,
    at: datetime | None,
    user_id: int,
) -> Post:
    """at is the moment to post. None means now."""
    time = time_of(at)
    content = _approved(db, content_id, version)
    post = add_post(db, request, content, at, time, user_id)
    try:
        db.commit()
    except IntegrityError:  # the database allows only one that is not cancelled
        db.rollback()
        older = db.scalar(
            select(Post).where(Post.content_id == content_id, Post.is_active)
        )
        state = NAMES[older.status] if older else "scheduled already"
        raise _conflict(f"This content is {state}.") from None
    return post


def _lock_post(
    db: CompanySession, post_id: int, version: int, allowed: set[PostStatus]
) -> Post:
    post = db.scalar(
        select(Post)
        .where(Post.id == post_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if post is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Post not found.")
    # The state says more than "somebody changed it", so it comes first.
    if post.status not in allowed:
        raise _conflict(f"This is not possible: the post is {NAMES[post.status]}.")
    if post.version != version:
        raise CHANGED_BY_SOMEONE_ELSE
    return post


def reschedule(
    db: CompanySession,
    request: Request,
    post_id: int,
    version: int,
    at: datetime | None,
    user_id: int,
) -> Post:
    """Another time, or another try after it failed or was missed."""
    time = time_of(at)
    db.commit()
    content_id = db.scalar(select(Post.content_id).where(Post.id == post_id))
    if content_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Post not found.")
    content = _approved(db, content_id, None)
    post = _lock_post(db, post_id, version, WAITING)
    account = _account(db, content.platform)
    post.content_version = content.version
    post.account_id, post.is_mock = account.id, account.is_mock
    post.channel_id, post.external_id = account.channel_id, None
    post.scheduled_at = time
    post.status = S.SCHEDULED
    post.tries, post.next_try_at = 0, None
    post.error, post.is_uncertain = None, False
    _record(db, request, "post_rescheduled", user_id, content)
    db.commit()
    return post


def cancel(
    db: CompanySession, request: Request, post_id: int, version: int, user_id: int
) -> Post:
    db.commit()
    post = _lock_post(db, post_id, version, WAITING)
    post.status = S.CANCELLED
    post.is_active = None  # makes room for another post of this content
    post.next_try_at = None
    _record(db, request, "post_cancelled", user_id, db.get(Content, post.content_id))
    db.commit()
    return post
