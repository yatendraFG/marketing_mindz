"""Which content may be posted. Only reads: the decisions are in contents.py.

The worker uses this too, so nothing here may approve anything.
"""

from sqlalchemy import select

from app.config import settings
from app.models import Content, ContentStatus, Topic, TopicStatus


def approved_contents():
    """The query for content that may be posted. Its topic must be approved too,
    and may not have changed since. Once the real AI is connected, samples do not
    count any more, even when they were approved.
    """
    query = (
        select(Content)
        .join(Topic, Topic.id == Content.topic_id)
        .where(
            Content.status == ContentStatus.APPROVED,
            Topic.status == TopicStatus.APPROVED,
            Content.topic_version == Topic.version,
        )
    )
    if settings.ai_mode != "mock":
        query = query.where(Content.is_sample.is_(False), Topic.is_sample.is_(False))
    return query.order_by(Topic.planned_on, Topic.id, Content.id)
