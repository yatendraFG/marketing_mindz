"""Each company's own sign-in at Facebook, through MarketMind's app at Meta.

A person presses "Connect Facebook", signs in on Facebook's page and agrees. Then the
person chooses a Page. Two tokens are kept, encrypted, and never leave the backend:

- the one of the person, for about 60 days: only for the list of Pages;
- the one of the chosen Page, which does not expire by itself: for posting. It ends
  when the person changes the password, takes the permission away or loses the role.
"""

from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import urlencode

from sqlalchemy import select

from app import meta, vault
from app.config import settings
from app.models import MetaConnection, utc_now
from app.provider import Problem
from app.tenancy import CompanySession

CALLBACK = "/api/accounts/meta/callback"
PURPOSE = "meta"


class Access(NamedTuple):
    person: str  # its token
    page_id: str | None
    page: str | None  # its token


def is_offered() -> bool:
    """Whether the person who runs MarketMind made an app at Meta."""
    return (
        settings.social_mode_default != "mock"
        and bool(settings.meta_app_id)
        and bool(settings.meta_app_secret.get_secret_value())
    )


def redirect_url() -> str:
    """Must be in the list of the app at Meta, letter for letter."""
    return settings.meta_redirect_url or settings.frontend_url + CALLBACK


def start(company_id: int, user_id: int) -> tuple[str, str]:
    """The address of Facebook's page, and the secret for the cookie."""
    ticket = vault.ticket(PURPOSE, company_id, user_id)
    query = {
        "client_id": settings.meta_app_id,
        "redirect_uri": redirect_url(),
        "response_type": "code",
        "state": ticket.state,
    }
    if settings.meta_config_id:  # "Facebook Login for Business" has them in there
        query["config_id"] = settings.meta_config_id
    else:
        # "rerequest" asks again for what was refused before.
        query |= {"scope": ",".join(meta.SCOPES), "auth_type": "rerequest"}
    return f"{meta.DIALOG}?{urlencode(query)}", ticket.secret


def locked(db: CompanySession) -> MetaConnection | None:
    return db.scalar(
        select(MetaConnection).with_for_update().execution_options(populate_existing=True)
    )


def keep_page(row: MetaConnection, page: meta.Page) -> None:
    row.page_id = page.channel.id
    row.page_token = vault.encrypt(page.token)
    row.has_ended = False


def access(db: CompanySession) -> Access:
    row = db.scalar(select(MetaConnection).execution_options(populate_existing=True))
    try:
        if row is None:
            raise Problem("Open Accounts, and connect Facebook first.")
        page = vault.decrypt(row.page_token) if row.page_token else None
        return Access(vault.decrypt(row.person_token), row.page_id, page)
    except vault.Unreadable:
        raise meta.SignInEnded(meta.SIGN_IN_AGAIN) from None
    finally:
        db.commit()  # so that nothing is locked while Facebook is asked


class ForWorker:
    """For posting: looked up only when it is needed, in a session of its own."""

    def __init__(
        self, open_session: Callable[[], CompanySession], company_id: int
    ) -> None:
        self._open, self._company_id = open_session, company_id

    def page_token(self, page_id: str | None = None) -> str:
        """page_id: the Page that the person saw when they planned the post."""
        with self._open() as db:
            db.enter_company(self._company_id)
            found = access(db)
        if found.page is None or (page_id and page_id != found.page_id):
            raise Problem("This Page is not connected any more. Connect it again.")
        return found.page

    def ended(self, page_token: str) -> None:
        """Facebook refused it. The page then asks to connect again."""
        with self._open() as db:
            db.enter_company(self._company_id)
            row = locked(db)
            try:  # somebody may have signed in again in the meantime
                if row and row.page_token and vault.decrypt(row.page_token) == page_token:
                    row.has_ended = True
            except vault.Unreadable:
                row.has_ended = True
            db.commit()


def save(db: CompanySession, user_id: int, token: str) -> MetaConnection:
    """After signing in. The caller saves the session."""
    row = locked(db)
    if row is None:
        row = MetaConnection()
        db.add(row)
    row.person_token = vault.encrypt(token)
    row.signed_in_by_id = user_id
    row.signed_in_at = utc_now()
    return row
