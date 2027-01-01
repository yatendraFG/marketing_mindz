"""The rules for approving topics.

    in review -> approved, rejected, or back with a request for changes

- Only people decide. Nothing that the worker runs may use this file.
- Editing a topic always puts it in review again, also when it was approved.
- After a request for changes, a person edits it, or the AI writes it again.
- Rejected topics are closed.
- On "Create post" a person approves by posting: see quick_posts.py.
"""

from fastapi import HTTPException, Request, status
from sqlalchemy import select

from app import audit
from app.config import settings
from app.models import ReviewAction, Topic, TopicReview, TopicStatus, utc_now
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.tenancy import CompanySession

S = TopicStatus
# Every decision is about a topic that is in review.
DECISIONS = {
    ReviewAction.APPROVED: S.APPROVED,
    ReviewAction.REJECTED: S.REJECTED,
    ReviewAction.REVISION_REQUESTED: S.REVISION_REQUESTED,
}
NAMES = {
    S.WAITING: "waiting for the AI to write it again",
    S.WRITING: "being written again by the AI",
    S.IN_REVIEW: "in review",
    S.REVISION_REQUESTED: "waiting for changes",
    S.REJECTED: "rejected, and therefore closed",
    S.APPROVED: "already approved",
}


def approved_topics():
    """The query for topics that content may be made from. Once the real AI is
    connected, samples do not count any more, even when they were approved.
    """
    query = select(Topic).where(Topic.status == S.APPROVED)
    if settings.ai_mode != "mock":
        query = query.where(Topic.is_sample.is_(False))
    return query.order_by(Topic.planned_on, Topic.id)


def _lock(
    db: CompanySession, versions: dict[int, int], commit: bool = True
) -> list[Topic]:
    """The topics as they are now. Others have to wait until we are finished.

    versions says for each ID what the user had on the screen.
    """
    if commit:
        db.commit()
    topics = db.scalars(
        select(Topic)
        .where(Topic.id.in_(versions))
        .order_by(Topic.id)  # always the same order, so nobody waits in a circle
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(topics) != len(versions):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    if any(topic.version != versions[topic.id] for topic in topics):
        raise CHANGED_BY_SOMEONE_ELSE
    return topics


def _require(topic: Topic, *allowed: TopicStatus) -> None:
    if topic.status not in allowed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This is not possible, because the topic “{topic.title}” is"
            f" {NAMES[topic.status]}.",
        )


def decide(
    db: CompanySession,
    request: Request,
    versions: dict[int, int],
    action: ReviewAction,
    user_id: int,
    comment: str | None = None,
) -> list[Topic]:
    """Saves what a person decided about exactly these versions: all, or none."""
    result = DECISIONS[action]
    comment = (comment or "").strip() or None
    if action is ReviewAction.REVISION_REQUESTED and comment is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Please write what should change."
        )
    topics = _lock(db, versions)
    for topic in topics:
        _require(topic, S.IN_REVIEW)
    for topic in topics:
        topic.status = result
        db.add(
            TopicReview(
                topic_id=topic.id,
                topic_version=versions[topic.id],
                action=action,
                comment=comment,
                user_id=user_id,
            )
        )
        # The comment itself stays out of the audit log.
        audit.record(
            db,
            f"topic_{action.value}",
            request,
            user_id=user_id,
            details={"name": topic.title},
        )
    db.commit()
    return topics


def _approve(db: CompanySession, topic: Topic, version: int, user_id: int) -> None:
    topic.status = S.APPROVED
    db.add(
        TopicReview(
            topic_id=topic.id,
            topic_version=version,
            action=ReviewAction.APPROVED,
            user_id=user_id,
        )
    )
    db.flush()  # fills in the version that content belongs to


def add_approved(db: CompanySession, topic: Topic, user_id: int) -> Topic:
    """A topic for a post that a person makes at once. The caller commits it."""
    topic.status = S.APPROVED
    db.add(topic)
    db.flush()
    _approve(db, topic, topic.version, user_id)
    return topic


def approve_directly(
    db: CompanySession, topic_id: int, version: int, user_id: int
) -> Topic:
    """A topic of the plan that a person posts about now. The caller commits it."""
    [topic] = _lock(db, {topic_id: version}, commit=False)
    _require(topic, S.IN_REVIEW, S.APPROVED)
    if topic.status is S.IN_REVIEW:
        _approve(db, topic, version, user_id)
    return topic


def open_for_editing(db: CompanySession, topic_id: int, version: int) -> Topic:
    """The topic, in review again. The caller changes and commits it."""
    [topic] = _lock(db, {topic_id: version})
    _require(topic, S.IN_REVIEW, S.REVISION_REQUESTED, S.APPROVED)
    topic.status = S.IN_REVIEW
    topic.error = None
    topic.changed_at = utc_now()
    return topic


def ask_ai_to_rewrite(
    db: CompanySession, request: Request, topic_id: int, version: int, user_id: int
) -> Topic:
    """Gives one topic back to the worker, after a request for changes."""
    [topic] = _lock(db, {topic_id: version})
    _require(topic, S.REVISION_REQUESTED)
    topic.status = S.WAITING
    topic.error = None
    audit.record(
        db,
        "topic_rewrite_requested",
        request,
        user_id=user_id,
        details={"name": topic.title},
    )
    db.commit()
    return topic
