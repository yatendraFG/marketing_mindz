"""The only place that talks to social platforms.

SOCIAL_MODE_DEFAULT in .env chooses what happens:
- "mock": nothing leaves this PC. Every account and post says that it is a mock.
- "buffer": Facebook and Instagram are real, through Buffer. See buffer.py.
  The other platforms stay mocks.
- "real": our own apps at the platforms. Not built yet, and refused until then.
"""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from app import buffer
from app.config import settings
from app.models import Platform


# Finds out what a company may use at Buffer. Only asked for real accounts.
FindAccess = Callable[[], buffer.Access]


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
    channel_id: str | None = None  # empty for a mock


class Posted(NamedTuple):
    url: str | None  # empty for a mock: there is nothing to look at
    # When this is given, it is still on its way: ask state() what became of it.
    external_id: str | None = None


def real_platforms() -> list[Platform]:
    return list(buffer.SERVICES) if settings.social_mode_default == "buffer" else []


def accounts_are_mock(platform: Platform) -> bool:
    if settings.social_mode_default == "real":
        raise NotPosted(
            "Real accounts are not connected yet. Set SOCIAL_MODE_DEFAULT to mock."
        )
    return platform not in real_platforms()


def channels(platform: Platform, access: FindAccess) -> list[buffer.Channel]:
    """The real accounts that this company can choose from."""
    if accounts_are_mock(platform):
        return []
    try:
        return buffer.channels(access(), platform)
    except buffer.BufferProblem as problem:
        raise NotPosted(str(problem)) from None


def publish(
    post: Post, *, is_mock: bool, access: FindAccess | None = None
) -> Posted:
    if is_mock is not accounts_are_mock(post.platform):
        raise NotPosted(
            "Nothing was posted, because this post belongs to a mock account. Open"
            " Accounts, connect your real account, and then schedule the post again."
            if is_mock
            else "Nothing was posted, because real accounts are switched off now."
        )
    if is_mock:
        return Posted(url=None)
    try:
        allowed = access()
        if not post.channel_id:
            raise NotPosted("The account is not connected any more. Connect it again.")
        made = buffer.create(
            allowed, post.platform, post.channel_id, post.text, post.files
        )
    except buffer.BufferProblem as problem:
        raise NotPosted(str(problem), temporary=problem.temporary) from None
    return Posted(url=None, external_id=made)


def state(external_id: str, access: FindAccess) -> buffer.State:
    """What became of a real post that was on its way."""
    return buffer.state(access(), external_id)


def numbers(external_ids: list[str], access: FindAccess) -> dict[str, buffer.Numbers]:
    """Empty after a sign-in: Buffer gives the numbers only to a personal key."""
    allowed = access()
    return {} if allowed.is_signed_in else buffer.numbers(allowed, external_ids)
