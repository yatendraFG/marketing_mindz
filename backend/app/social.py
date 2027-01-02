"""The only place that talks to social platforms.

SOCIAL_MODE_DEFAULT in .env chooses what happens:
- "mock": nothing leaves this PC. Every account and post says that it is a mock.
- "buffer": Facebook and Instagram are real, through Buffer. See buffer.py. With our
  own app at Meta, a company can also connect Facebook without Buffer. See meta.py.
- "real": only our own app at Meta, so Facebook is real. Refused without that app.
The other platforms stay mocks.
"""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from app import buffer, meta, meta_login
from app.config import settings
from app.models import Platform
from app.provider import Channel, Numbers, Problem, State

class Access(NamedTuple):
    """Finds out what a company may use, only when a real account needs it."""

    buffer: Callable[[], buffer.Access]
    facebook: meta_login.ForWorker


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
    if settings.social_mode_default == "buffer":
        return list(buffer.SERVICES)
    return [Platform.FACEBOOK] if meta_login.is_offered() else []


def accounts_are_mock(platform: Platform) -> bool:
    if settings.social_mode_default == "real" and not meta_login.is_offered():
        raise NotPosted(
            "Real accounts are not connected yet. Enter META_APP_ID and META_APP_SECRET"
            " in .env, or set SOCIAL_MODE_DEFAULT to mock."
        )
    return platform not in real_platforms()


def buffer_channels(platform: Platform, access: buffer.Access) -> list[Channel]:
    return buffer.channels(access, platform)


def _is_meta(name: str) -> bool:
    return name.startswith(meta.PREFIX)


def _check_buffer() -> None:
    if settings.social_mode_default != "buffer":
        raise NotPosted("Accounts of Buffer are switched off now. Connect it again.")


def _create(post: Post, access: Access) -> str:
    if not _is_meta(post.channel_id):
        _check_buffer()
        return buffer.create(
            access.buffer(), post.platform, post.channel_id, post.text, post.files
        )
    if not meta_login.is_offered():
        raise NotPosted("Posting on Facebook without Buffer is switched off now.")
    token = access.facebook.page_token(post.channel_id)
    try:
        return meta.create(post.channel_id, token, post.text, post.files)
    except meta.SignInEnded:
        access.facebook.ended(token)
        raise


def publish(post: Post, *, is_mock: bool, access: Access | None = None) -> Posted:
    if is_mock is not accounts_are_mock(post.platform):
        raise NotPosted(
            "Nothing was posted, because this post belongs to a mock account. Open"
            " Accounts, connect your real account, and then schedule the post again."
            if is_mock
            else "Nothing was posted, because real accounts are switched off now."
        )
    if is_mock:
        return Posted(url=None)
    if not post.channel_id:
        raise NotPosted("The account is not connected any more. Connect it again.")
    try:
        made = _create(post, access)
    except Problem as problem:
        raise NotPosted(str(problem), temporary=problem.temporary) from None
    return Posted(url=None, external_id=made)


def state(external_id: str, access: Access) -> State:
    """What became of a real post that was on its way."""
    if _is_meta(external_id):
        return meta.state(external_id, access.facebook.page_token())
    return buffer.state(access.buffer(), external_id)


def numbers(external_ids: list[str], access: Access) -> dict[str, Numbers]:
    """All of them must come from the same place: see groups()."""
    if _is_meta(external_ids[0]):
        token = access.facebook.page_token()
        try:
            return meta.numbers(external_ids, token)
        except meta.SignInEnded:
            access.facebook.ended(token)
            raise
    allowed = access.buffer()
    # After a sign-in, Buffer gives none: only to a personal key.
    return {} if allowed.is_signed_in else buffer.numbers(allowed, external_ids)


def groups(external_ids: list[str]) -> list[list[str]]:
    """Those of Facebook and of Buffer apart, so that one cannot stop the other."""
    of_meta = [name for name in external_ids if _is_meta(name)]
    of_buffer = [name for name in external_ids if not _is_meta(name)]
    return [group for group in (of_meta, of_buffer) if group]
