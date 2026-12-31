"""The only place that talks to social platforms. Everything else calls publish().

SOCIAL_MODE_DEFAULT in .env chooses what happens:
- "mock": nothing leaves this PC. Every account and post says that it is a mock.
- "real": official APIs with OAuth. Built in Stage 12, and refused until then.
"""

from pathlib import Path
from typing import NamedTuple

from app.config import settings
from app.models import Platform


class NotPosted(Exception):
    """It is certain that nothing was posted. The message is shown to the user.

    Any other exception means that nobody knows, so it is never tried again
    without a person.
    """

    def __init__(self, message: str, *, temporary: bool = False) -> None:
        super().__init__(message)
        self.temporary = temporary  # trying again soon may help


class Post(NamedTuple):
    platform: Platform
    title: str | None
    text: str
    files: list[Path]


class Posted(NamedTuple):
    url: str | None  # empty for a mock: there is nothing to look at


def accounts_are_mock() -> bool:
    if settings.social_mode_default == "mock":
        return True
    raise NotPosted(
        "Real accounts are not connected yet. Set SOCIAL_MODE_DEFAULT to mock."
    )


def publish(post: Post, *, is_mock: bool) -> Posted:
    if is_mock and accounts_are_mock():
        return Posted(url=None)
    raise NotPosted("Real posting is not built yet.")
