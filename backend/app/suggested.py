"""For whom, why, where and how: the parts that recommendations and topics share."""

from datetime import time
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel

from app.models import Platform, PostType, Priority
from app.research_tasks import Line

NAMES = ("audience", "objective", "platform", "post_type", "priority")


def _plain(moment: time | None) -> time | None:
    """Hours and minutes, without a time zone: it is where the company is."""
    return moment and moment.replace(second=0, microsecond=0, tzinfo=None)


ClockTime = Annotated[time | None, AfterValidator(_plain)]


class SuggestedText(BaseModel):
    """What the AI answers. It may leave out what it cannot base on a fact."""

    audience: Line | None = None
    objective: Line | None = None
    platform: Platform | None = None
    post_type: PostType | None = None
    priority: Priority | None = None


def values_of(one: Any) -> dict[str, Any]:
    return {name: getattr(one, name) for name in NAMES}


RULES = """ For each one also give: audience, one of the company's audiences; objective,
in a few words, which of the company's objectives or marketing goals it serves;
platform, the best social media platform for it, and only one of "platforms" when the
company named them; post_type, which that platform accepts (YouTube takes only videos,
Instagram and Pinterest need a picture or video); and priority: how much it helps the
objectives, compared with the others."""
SAMPLE = {
    "audience": "Sample audience",
    "objective": "Sample objective",
    "platform": Platform.LINKEDIN,
    "post_type": PostType.PICTURE,
    "priority": Priority.MEDIUM,
}
