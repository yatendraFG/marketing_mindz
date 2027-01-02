"""Which real accounts a company can reach: through Buffer, its own Facebook, or both."""

from collections.abc import Callable

from sqlalchemy import select

from app import buffer_login, meta, meta_login, social
from app.config import settings
from app.models import BufferConnection, MetaConnection, Platform
from app.provider import Channel, Problem
from app.tenancy import CompanySession


def for_worker(
    open_session: Callable[[], CompanySession], company_id: int
) -> social.Access:
    return social.Access(
        buffer_login.for_worker(open_session, company_id),
        meta_login.ForWorker(open_session, company_id),
    )


def channels(db: CompanySession, company_id: int, platform: Platform) -> list[Channel]:
    """The real accounts to choose from. Empty where accounts are mocks."""
    if social.accounts_are_mock(platform):
        return []
    has_buffer = settings.social_mode_default == "buffer"
    is_ready = has_buffer and (
        buffer_login.uses_key(company_id)
        or db.scalar(select(BufferConnection.id)) is not None
    )
    use_meta = (
        platform is Platform.FACEBOOK
        and meta_login.is_offered()
        and (not is_ready or db.scalar(select(MetaConnection.id)) is not None)
    )
    found, problems = [], []
    if use_meta:
        try:
            person = meta_login.access(db).person
            found += [page.channel for page in meta.pages(person)]
        except Problem as problem:
            problems.append(problem)
    if is_ready or (has_buffer and not use_meta):
        try:
            rows = social.buffer_channels(platform, buffer_login.access(db, company_id))
            # The same Page can be there twice, so its name says which one it is.
            note = " through Buffer" if use_meta else ""
            found += [row._replace(kind=row.kind + note) for row in rows]
        except Problem as problem:
            problems.append(problem)
    if problems and not found:
        raise social.NotPosted(str(problems[0]))
    return found
