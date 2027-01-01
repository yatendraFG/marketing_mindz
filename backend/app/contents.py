"""The rules for making and approving content: one text for each topic and platform.

    waiting -> writing -> draft (or failed) -> in review
    in review -> approved, rejected, or back with a request for changes

- Content is only written for approved topics.
- When a topic changes later, its content stays, and shows that it is older.
- Before the AI writes a text again, the old one is saved with the comment.
- Only people decide. Nothing that the worker runs may use this file.
- Content with problems, such as a text over the limit, cannot go to review.
- Another text or other files make it a draft again, also after an approval.
- An approval counts for one version of the topic. When the topic changes, both
  need a new approval.
- Rejected content is closed.
- As long as a post is planned, the content cannot change. Published content is
  closed. See publishing.py.
- On "Create post" a person approves by posting: see quick_posts.py.
- A platform can be taken away again, except while the AI is writing, and not
  once somebody has decided about it: that history stays.
"""

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select

from app import audit, claims
from app.models import (
    Content,
    ContentMedia,
    ContentReview,
    ContentRewrite,
    ContentStatus,
    ContentText,
    Media,
    Platform,
    Post,
    PostStatus,
    ReviewAction,
    Topic,
    utc_now,
)
from app.platforms import NAMES as PLATFORM_NAMES
from app.platforms import media_problems, text_problems
from app.profile import CHANGED_BY_SOMEONE_ELSE
from app.tenancy import CompanySession
from app.topics import approved_topics

S = ContentStatus
TEXT_FIELDS = tuple(ContentText.__annotations__)
DECISIONS = {
    ReviewAction.APPROVED: S.APPROVED,
    ReviewAction.REJECTED: S.REJECTED,
    ReviewAction.REVISION_REQUESTED: S.REVISION_REQUESTED,
}
# There is a text, and the AI is not busy with it.
WITH_TEXT = {S.DRAFT, S.IN_REVIEW, S.REVISION_REQUESTED, S.REJECTED, S.APPROVED}
OPEN = (WITH_TEXT - {S.REJECTED}) | {S.FAILED}
NAMES = {
    S.WAITING: "waiting for the AI",
    S.WRITING: "being written by the AI",
    S.FAILED: "not written yet",
    S.DRAFT: "a draft",
    S.IN_REVIEW: "in review",
    S.REVISION_REQUESTED: "waiting for changes",
    S.REJECTED: "rejected, and therefore closed",
    S.APPROVED: "already approved",
}


def _approved_topic(db: CompanySession, topic_id: int) -> Topic:
    """The topic, locked, so that nobody edits it until we are finished."""
    topic = db.scalar(
        approved_topics()
        .where(Topic.id == topic_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if topic is not None:
        return topic
    if db.get(Topic, topic_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        "Approve the topic first. Content is only made for approved topics.",
    )


def _lock_all(db: CompanySession, versions: dict[int, int]) -> list[Content]:
    """The contents as they are now. Others have to wait until we are finished.

    versions says for each ID what the user had on the screen.
    """
    contents = db.scalars(
        select(Content)
        .where(Content.id.in_(versions))
        .order_by(Content.id)  # always the same order, so nobody waits in a circle
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(contents) != len(versions):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    if any(content.version != versions[content.id] for content in contents):
        raise CHANGED_BY_SOMEONE_ELSE
    return contents


def _lock(db: CompanySession, content_id: int, version: int, allowed=OPEN) -> Content:
    [content] = _lock_all(db, {content_id: version})
    _require(content, allowed)
    # Locked too, because otherwise MySQL could show an older state.
    post = db.scalar(
        select(Post.status)
        .where(Post.content_id == content_id, Post.is_active)
        .with_for_update(read=True)
    )
    if post is PostStatus.PUBLISHED:
        raise _impossible(content, "published, and therefore closed")
    if post is not None:
        raise _impossible(content, "planned for posting. Cancel that first")
    return content


def _require(content: Content, allowed: set[ContentStatus]) -> None:
    if content.status not in allowed:
        raise _impossible(content, NAMES[content.status])


def _impossible(content: Content, reason: str) -> HTTPException:
    name = PLATFORM_NAMES[content.platform]
    return HTTPException(
        status.HTTP_409_CONFLICT,
        f"This is not possible, because the content for {name} is {reason}.",
    )


def _require_no_problems(db: CompanySession, content: Content) -> None:
    files = db.scalars(
        select(Media)
        .join(ContentMedia, ContentMedia.media_id == Media.id)
        .where(ContentMedia.content_id == content.id)
    ).all()
    platform = content.platform
    problems = text_problems(platform, content) + media_problems(platform, files)
    if problems:
        name = PLATFORM_NAMES[platform]
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The content for {name} cannot be posted like this. " + " ".join(problems),
        )


def _record(db, request, action: str, user_id: int, topic: Topic, platforms) -> None:
    audit.record(
        db,
        action,
        request,
        user_id=user_id,
        details={"name": topic.title, "platforms": [str(name) for name in platforms]},
    )


def choose_platforms(
    db: CompanySession,
    request: Request,
    topic_id: int,
    topic_version: int,
    platforms: set[Platform],
    user_id: int,
) -> list[Content]:
    """Asks the AI for content for each platform that has none yet."""
    db.commit()
    topic = _approved_topic(db, topic_id)
    if topic.version != topic_version:
        raise CHANGED_BY_SOMEONE_ELSE
    existing = db.scalars(select(Content.platform).where(Content.topic_id == topic_id))
    missing = set(platforms) - set(existing)
    new = [
        Content(
            topic_id=topic_id,
            topic_version=topic.version,
            platform=platform,
            requested_by_id=user_id,
        )
        for platform in Platform  # always in the same order
        if platform in missing
    ]
    if new:
        db.add_all(new)
        names = [content.platform for content in new]
        _record(db, request, "content_requested", user_id, topic, names)
    db.commit()
    return new


def _forget_error(content: Content) -> None:
    """What to check in the text still counts until the text itself is changed."""
    if not claims.is_note(content.error):
        content.error = None


def open_for_editing(db: CompanySession, content_id: int, version: int) -> Content:
    """The content as a draft. The caller changes and commits it.

    After a failure a person can also write the text without the AI.
    """
    db.commit()
    content = _lock(db, content_id, version)
    if content.status is S.FAILED:
        content.is_sample = False
    content.status = S.DRAFT  # an approval was for the old text
    _forget_error(content)
    content.changed_at = utc_now()
    return content


def choose_media(
    db: CompanySession, content_id: int, version: int, media_ids: set[int]
) -> Content | None:
    """Uses exactly these files of the topic, as a draft. The caller commits it.

    Nothing comes back when they were chosen already.
    """
    db.commit()
    # Locked before the content, so that nobody removes a file in the meantime.
    topics = db.scalars(
        select(Media.topic_id).where(Media.id.in_(media_ids)).with_for_update()
    ).all()
    content = _lock(db, content_id, version)
    if topics != [content.topic_id] * len(media_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    chosen = ContentMedia.content_id == content_id
    if set(db.scalars(select(ContentMedia.media_id).where(chosen))) == media_ids:
        return None
    db.execute(delete(ContentMedia).where(chosen))
    db.add_all(
        ContentMedia(content_id=content_id, media_id=media_id)
        for media_id in sorted(media_ids)
    )
    content.changed_at = utc_now()  # another version, as for a new text
    if content.status is not S.FAILED:
        content.status = S.DRAFT
    return content


def remove_platform(
    db: CompanySession, request: Request, content_id: int, version: int, user_id: int
) -> None:
    """Removes the content with its history. The files of the topic stay."""
    db.commit()
    content = _lock(db, content_id, version, OPEN | {S.REJECTED})
    decided = select(ContentReview.id).where(
        ContentReview.content_id == content_id,
        ContentReview.action != ReviewAction.SUBMITTED,
    )
    if db.scalar(decided.limit(1)) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Somebody has already decided about this content."
            " It stays, so that the history is complete.",
        )
    topic = db.get(Topic, content.topic_id)
    _record(db, request, "content_removed", user_id, topic, [content.platform])
    db.delete(content)
    db.commit()


def ask_ai_to_write_again(
    db: CompanySession,
    request: Request,
    content_id: int,
    version: int,
    comment: str | None,
    user_id: int,
) -> Content:
    """Gives the content of one platform back to the worker.

    The old text stays in place until the worker has a new one. Without a comment
    the AI follows the last request for changes, when that is still open.
    """
    comment = (comment or "").strip()
    db.commit()
    found = db.get(Content, content_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    # Always the topic first, as in choose_platforms, so nobody waits in a circle.
    topic = _approved_topic(db, found.topic_id)
    content = _lock(db, content_id, version)
    if content.status is not S.FAILED:
        if not comment and content.status is S.REVISION_REQUESTED:
            comment = db.scalar(
                select(ContentReview.comment)
                .where(ContentReview.content_id == content_id)
                .order_by(ContentReview.id.desc())
                .limit(1)
            )
        if not comment:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Please write what should change.",
            )
        db.add(
            ContentRewrite(
                content_id=content.id,
                content_version=content.version,
                comment=comment,
                is_sample=content.is_sample,
                user_id=user_id,
                **{name: getattr(content, name) for name in TEXT_FIELDS},
            )
        )
    content.status = S.WAITING
    content.error = None
    # The comment itself stays out of the audit log.
    names = [content.platform]
    _record(db, request, "content_rewrite_requested", user_id, topic, names)
    db.commit()
    return content


# Approving


def _review(
    db: CompanySession, content: Content, topic: Topic, action, user_id: int, comment=None
) -> None:
    db.add(
        ContentReview(
            content_id=content.id,
            content_version=content.version,
            topic_version=topic.version,
            action=action,
            comment=comment,
            user_id=user_id,
        )
    )


def submit(
    db: CompanySession, request: Request, content_id: int, version: int, user_id: int
) -> Content:
    """Sends a draft to review.

    Approved content can go again when its topic was changed and approved since.
    """
    db.commit()
    found = db.get(Content, content_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.")
    topic = _approved_topic(db, found.topic_id)
    content = _lock(db, content_id, version, {S.DRAFT, S.APPROVED})
    if content.status is S.APPROVED and content.topic_version == topic.version:
        raise _impossible(content, NAMES[S.APPROVED])
    _require_no_problems(db, content)
    _review(db, content, topic, ReviewAction.SUBMITTED, user_id)
    content.status = S.IN_REVIEW
    _forget_error(content)
    _record(db, request, "content_submitted", user_id, topic, [content.platform])
    db.commit()
    return content


def add_approved(
    db: CompanySession,
    topic: Topic,
    texts: dict[Platform, dict[str, str | None]],
    files: list[Media],
    user_id: int,
) -> list[Content]:
    """Content that a person wrote and posts at once. The caller commits it."""
    used = db.scalars(select(Content.platform).where(Content.topic_id == topic.id))
    if taken := [PLATFORM_NAMES[name] for name in used if name in texts]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This idea already has content for {', '.join(taken)}. Open it there.",
        )
    made = [
        Content(
            topic_id=topic.id,
            topic_version=topic.version,
            platform=platform,
            status=S.APPROVED,
            is_sample=False,
            requested_by_id=user_id,
            **values,
        )
        for platform, values in texts.items()
    ]
    db.add_all(made)
    db.flush()
    db.add_all(
        ContentMedia(content_id=content.id, media_id=file.id)
        for content in made
        for file in files
    )
    db.flush()
    for content in made:
        _require_no_problems(db, content)
        _review(db, content, topic, ReviewAction.APPROVED, user_id)
    return made


def decide(
    db: CompanySession,
    request: Request,
    versions: dict[int, tuple[int, int]],
    action: ReviewAction,
    user_id: int,
    comment: str | None = None,
) -> list[Content]:
    """Saves what a person decided about exactly these versions: all, or none.

    versions says for each ID which version of the content, and of its topic, the
    user had on the screen.
    """
    result = DECISIONS[action]
    comment = (comment or "").strip() or None
    if action is ReviewAction.REVISION_REQUESTED and comment is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Please write what should change."
        )
    db.commit()
    # Always the topics first, as in choose_platforms, so nobody waits in a circle.
    of_these = select(Content.topic_id).where(Content.id.in_(versions))
    topic_ids = set(db.scalars(of_these))
    topics = {
        topic.id: topic
        for topic in db.scalars(
            select(Topic)
            .where(Topic.id.in_(topic_ids))
            .order_by(Topic.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    contents = _lock_all(db, {id_: seen for id_, (seen, _) in versions.items()})
    for content in contents:
        topic = topics[content.topic_id]
        if topic.version != versions[content.id][1]:
            raise CHANGED_BY_SOMEONE_ELSE
        _require(content, {S.IN_REVIEW})
        if action is ReviewAction.APPROVED:
            _approved_topic(db, topic.id)
            _require_no_problems(db, content)
    for content in contents:
        topic = topics[content.topic_id]
        _review(db, content, topic, action, user_id, comment)
        content.status = result
        if action is ReviewAction.APPROVED:
            content.topic_version = topic.version
        # The comment itself stays out of the audit log.
        platforms = [content.platform]
        _record(db, request, f"content_{action.value}", user_id, topic, platforms)
    db.commit()
    return contents
