"""Publishes what is due. The worker runs this every few seconds.

People decide what is posted and when: see publishing.py. This only follows, and
checks everything once more right before posting:

- A post that is more than 10 minutes late is never sent, but marked as missed.
- A post is marked as "publishing" before the platform is asked. When the program
  stops in between, nobody knows whether it was posted, so a person must look.
- Only after an answer that nothing was posted is it tried again, up to 3 times.
- A real post is still on its way when Buffer has taken it. It stays "publishing",
  and the publisher asks what became of it until it is known.
"""

import logging
from contextlib import AbstractContextManager
from datetime import datetime, timedelta

from sqlalchemy import Engine, or_, select

from app import audit, buffer_login, social, storage
from app.approved import approved_contents
from app.models import (
    AccountStatus,
    Company,
    CompanyStatus,
    Content,
    ContentMedia,
    Media,
    Post,
    PostStatus,
    SocialAccount,
    Topic,
    utc_now,
)
from app.platforms import RULES, media_problems, posted_text, text_problems
from app.tenancy import ALL_COMPANIES, CompanySession

MAX_DELAY = timedelta(minutes=10)
MAX_TRIES = 3
SECONDS_BEFORE_NEXT_TRY = 60
SECONDS_BEFORE_ASKING = 10  # what became of a real post
LONGEST_WAY = timedelta(minutes=30)
UNCERTAIN = (
    "Something went wrong while posting, so it is not known whether it was posted."
    " Look at the platform first."
)
S = PostStatus

logger = logging.getLogger("worker")


def publish_due(engine: Engine, lock: AbstractContextManager[bool]) -> None:
    """lock says whether this is the only program that publishes."""
    with lock as allowed:
        if not allowed:
            return
        _pick_up_leftovers(engine)
        _follow_up(engine)
        while found := _next(engine):
            publish(engine, *found)


def _access(engine: Engine, company_id: int) -> social.FindAccess:
    return buffer_login.for_worker(lambda: CompanySession(engine), company_id)


def _pick_up_leftovers(engine: Engine) -> None:
    """Nobody else publishes now, so these were left behind by a crash."""
    with CompanySession(engine) as db:
        found = db.execute(
            select(Post.id, Post.company_id).where(
                Post.status == S.PUBLISHING, Post.external_id.is_(None)
            ),
            execution_options=ALL_COMPANIES,
        ).all()
    for post_id, company_id in found:
        _finish(engine, post_id, company_id, error=UNCERTAIN, is_uncertain=True)


def _follow_up(engine: Engine) -> None:
    """Asks once about each real post that is on its way."""
    now = utc_now()
    with CompanySession(engine) as db:
        found = db.execute(
            select(Post.id, Post.company_id, Post.external_id, Post.scheduled_at).where(
                Post.status == S.PUBLISHING,
                Post.external_id.is_not(None),
                Post.next_try_at <= now,
            ),
            execution_options=ALL_COMPANIES,
        ).all()
    for post_id, company_id, external_id, scheduled_at in found:
        try:
            state = social.state(external_id, _access(engine, company_id))
        except Exception as error:  # asking changes nothing, so it is asked again
            logger.warning("Post %s: %s", post_id, type(error).__name__)
            state = None
        if state is not None and state.is_sent:
            result = {"url": state.url}
        elif state is not None and state.error:
            result = {"error": state.error, "is_uncertain": state.needs_person}
        elif now - scheduled_at > LONGEST_WAY:
            result = {"error": UNCERTAIN, "is_uncertain": True}
        else:
            result = {"external_id": external_id}
        _finish(engine, post_id, company_id, **result)


def _next(engine: Engine) -> tuple[int, int] | None:
    """Looks across all companies, and returns only an ID and its company."""
    now = utc_now()
    with CompanySession(engine) as db:
        return db.execute(
            select(Post.id, Post.company_id)
            .join(Company, Company.id == Post.company_id)
            .where(
                Post.status == S.SCHEDULED,
                Post.scheduled_at <= now,
                or_(Post.next_try_at.is_(None), Post.next_try_at <= now),
                Company.status == CompanyStatus.ACTIVE,
            )
            .order_by(Post.scheduled_at, Post.id)
            .limit(1),
            execution_options=ALL_COMPANIES,
        ).one_or_none()


def _lock_post(db: CompanySession, post_id: int) -> Post | None:
    return db.scalar(
        select(Post)
        .where(Post.id == post_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _problem(db: CompanySession, post: Post, content: Content, files) -> str | None:
    """Why this post may not go out now. The content is locked."""
    account = db.get(SocialAccount, post.account_id)
    if account.status is not AccountStatus.CONNECTED:
        return "The account is not connected any more. Connect it again."
    if account.is_mock is not post.is_mock:
        return "The account was changed. Check the post, and schedule it again."
    if account.channel_id != post.channel_id:
        return "Another account is connected now. Check the post, and schedule it again."
    if content is None or content.version != post.content_version:
        return "The approval does not count any more. Approve the topic and content."
    if content.is_sample and not account.is_mock:
        return "This content is only a sample. It cannot be posted for real."
    problems = text_problems(content.platform, content)
    problems += media_problems(content.platform, files)
    return " ".join(problems) or None


def _start(db: CompanySession, post_id: int) -> tuple[social.Post, bool] | None:
    """Marks it as "publishing", and returns what to post. None: nothing to do."""
    ids = db.execute(
        select(Content.id, Content.topic_id)
        .join(Post, Post.content_id == Content.id)
        .where(Post.id == post_id)
    ).one_or_none()
    if ids is None:
        return None
    # The same order as when people change something, so nobody waits in a circle.
    db.scalar(select(Topic.id).where(Topic.id == ids.topic_id).with_for_update())
    content = db.scalar(
        approved_contents()
        .where(Content.id == ids.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    post = _lock_post(db, post_id)
    now = utc_now()
    if post.status is not S.SCHEDULED or post.scheduled_at > now:
        return None  # cancelled or moved in the meantime
    if now - post.scheduled_at > MAX_DELAY:
        _set_missed(db, post, now)
        return None
    files = db.scalars(
        select(Media)
        .join(ContentMedia, ContentMedia.media_id == Media.id)
        .where(ContentMedia.content_id == post.content_id)
        .order_by(Media.id)
    ).all()
    if problem := _problem(db, post, content, files):
        _set_failed(db, post, problem)
        return None
    rules = RULES[content.platform]
    # What is posted is kept here, so that the history stays right.
    post.title = content.title if rules.title_limit else None
    post.text = posted_text(content.platform, content)
    post.files = [file.name for file in files]
    post.status = S.PUBLISHING
    post.tries += 1
    paths = [storage.path_of(file.company_id, file.storage_key) for file in files]
    order = social.Post(
        content.platform, post.title, post.text, paths, post.channel_id
    )
    return order, post.is_mock


def _set_missed(db: CompanySession, post: Post, now: datetime) -> None:
    if post.tries:  # it was tried in time, and never worked
        _set_failed(db, post, post.error)
        return
    post.status = S.MISSED
    post.error = "The worker was not running at this time, so nothing was posted."
    _record(db, "post_missed", post)


def _set_failed(db: CompanySession, post: Post, error: str) -> None:
    post.status = S.FAILED
    post.error = error[:500]
    post.next_try_at = None
    _record(db, "post_failed", post)


def _record(db: CompanySession, action: str, post: Post) -> None:
    """Without a person: they are recorded when they schedule it."""
    title, platform = db.execute(
        select(Topic.title, Content.platform)
        .join(Content, Content.topic_id == Topic.id)
        .where(Content.id == post.content_id)
    ).one()
    details = {"name": title, "platforms": [platform.value]}
    audit.record(db, action, details=details)


def publish(engine: Engine, post_id: int, company_id: int) -> None:
    """From here on, the session can only reach this company's data."""
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        started = _start(db, post_id)
        db.commit()
    if started is None:
        return
    order, is_mock = started
    try:
        if not all(path.is_file() for path in order.files):
            raise social.NotPosted("A picture or video is missing on the server PC.")
        posted = social.publish(
            order, is_mock=is_mock, access=_access(engine, company_id)
        )
    except social.NotPosted as problem:
        result = {"error": str(problem), "again": problem.temporary}
    except Exception as error:
        # The type alone leaks no details.
        logger.warning("Post %s: %s", post_id, type(error).__name__)
        result = {"error": UNCERTAIN, "is_uncertain": True}
    else:
        result = {"url": posted.url, "external_id": posted.external_id}
    _finish(engine, post_id, company_id, **result)


def _finish(
    engine: Engine,
    post_id: int,
    company_id: int,
    *,
    url: str | None = None,
    external_id: str | None = None,
    error: str | None = None,
    again: bool = False,
    is_uncertain: bool = False,
) -> None:
    with CompanySession(engine) as db:
        db.enter_company(company_id)
        post = _lock_post(db, post_id)
        if post is None or post.status is not S.PUBLISHING:
            return
        post.is_uncertain = is_uncertain
        if external_id is not None:  # on its way
            post.external_id = external_id
            post.next_try_at = utc_now() + timedelta(seconds=SECONDS_BEFORE_ASKING)
        elif error is None:
            post.status = S.PUBLISHED
            post.published_at = utc_now()
            post.url = url
            post.error = post.next_try_at = None
            _record(db, "post_published", post)
        elif again and post.tries < MAX_TRIES:
            post.status = S.SCHEDULED
            post.error = error[:500]
            wait = SECONDS_BEFORE_NEXT_TRY * post.tries
            post.next_try_at = utc_now() + timedelta(seconds=wait)
        else:
            _set_failed(db, post, error)
        state = post.status.value
        db.commit()
    logger.info("Post %s: %s", post_id, state)
