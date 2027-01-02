"""Posts on real Facebook Pages through Meta's own Graph API.

Only social.py and meta_login.py use this. The person signs in on Facebook's own
page, so MarketMind never sees a password. Instagram is not built yet: it takes
pictures only from a public web address.

Until Meta has reviewed the app, only people with a role on it can sign in, and only
they can see what it posts.

Checked on 2027-01-02:
- https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow
- https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived
- https://developers.facebook.com/docs/graph-api/reference/page/feed (photos, videos)
- https://developers.facebook.com/docs/graph-api/guides/error-handling
- https://developers.facebook.com/docs/graph-api/reference/insights
The state of a video is not described there. When it cannot be read, a person looks.
"""

import hashlib
import hmac
import json
import logging
from pathlib import Path
from typing import Any, NamedTuple

from app.config import settings
from app.models import Metric, utc_now
from app.provider import Channel, Numbers, Problem, State, Unclear

VERSION = "v27.0"  # until at least the end of 2028
DIALOG = f"https://www.facebook.com/{VERSION}/dialog/oauth"
URL = f"https://graph.facebook.com/{VERSION}"
VIDEO_URL = f"https://graph-video.facebook.com/{VERSION}"
NEEDED = ("pages_show_list", "pages_read_engagement", "pages_manage_posts")
SCOPES = (*NEEDED, "read_insights")  # without the last one there are only fewer numbers
SECONDS = 30
SECONDS_FOR_A_FILE = 300
MAX_LISTS = 10  # of 100 Pages each
# The IDs of Meta begin with this in our tables, so that they are never mixed up
# with those of Buffer.
PREFIX = "meta:"
VIDEO = "video:"
TOO_MANY = {4, 17, 32, 341, 613, 80001}
SIGN_IN_AGAIN = (
    "Facebook does not accept the sign-in any more. Open Accounts, and connect"
    " Facebook again."
)

logger = logging.getLogger("worker")
# It writes every address into the log, and here some of them have a token.
logging.getLogger("httpx").setLevel(logging.WARNING)


class SignInEnded(Problem):
    """Facebook does not accept this token any more."""


class Page(NamedTuple):
    channel: Channel
    token: str  # belongs to this Page, and does not expire by itself


def _proof(token: str) -> str:
    """Shows that the question comes from our app, and not from a stolen token."""
    secret = settings.meta_app_secret.get_secret_value().encode()
    return hmac.new(secret, token.encode(), hashlib.sha256).hexdigest()


def _signed(token: str) -> dict[str, str]:
    return {"access_token": token, "appsecret_proof": _proof(token)}


def _refusal(error: dict[str, Any], status: int) -> Problem | None:
    """None: it is not certain that nothing happened."""
    code = error.get("code")
    if not isinstance(code, int):
        return None
    if code in (102, 190):
        return SignInEnded(SIGN_IN_AGAIN)
    if code == 10 or 200 <= code <= 299:
        return Problem(
            "Facebook did not allow it. Connect Facebook again and agree to"
            " everything, with a person who may create posts on this Page."
        )
    if code in TOO_MANY or status == 429:
        return Problem("The limit of Facebook is reached for now.", temporary=True)
    if code == 368:
        return Problem("Facebook blocks posts of this account for now. Look there first.")
    if code == 506:
        return Problem("Facebook refused it: the same post was there just before.")
    if code == 100:
        said = str(error.get("error_user_msg") or "no reason was given")
        return Problem(f"Facebook did not accept it: {said}"[:500])
    return None


def _ask(method: str, url: str, *, seconds: int = SECONDS, **rest: Any) -> dict[str, Any]:
    import httpx  # not needed while the accounts are mocks

    try:
        response = httpx.request(
            method, url, timeout=httpx.Timeout(seconds, connect=SECONDS), **rest
        )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Problem(
            "Facebook could not be reached. Is the internet on?", temporary=True
        ) from None
    except httpx.HTTPError as error:
        raise Unclear(type(error).__name__) from None
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Unclear(str(response.status_code))
    error = body.get("error")
    if response.status_code == 200 and not error:
        return body
    error = error if isinstance(error, dict) else {}
    about = f"{error.get('code')}/{error.get('error_subcode')}"
    logger.warning("Facebook answered %s, error %s", response.status_code, about)
    raise _refusal(error, response.status_code) or Unclear(about)


def _read(path: str, token: str, **query: Any) -> dict[str, Any]:
    """A question that changes nothing, so a strange answer does no harm."""
    try:
        return _ask("GET", f"{URL}/{path}", params=query | _signed(token))
    except Unclear:
        raise Problem(
            "Facebook has a problem at the moment. Please try again later.",
            temporary=True,
        ) from None


# Signing in


def _token(**query: str) -> str:
    query |= {
        "client_id": settings.meta_app_id,
        "client_secret": settings.meta_app_secret.get_secret_value(),
    }
    try:
        return str(_ask("GET", f"{URL}/oauth/access_token", params=query)["access_token"])
    except (Unclear, KeyError):
        raise Problem("Facebook did not accept the sign-in.") from None


def exchange(code: str, redirect_url: str) -> str:
    """A token of the person, for about 60 days."""
    short = _token(code=code, redirect_uri=redirect_url)
    return _token(grant_type="fb_exchange_token", fb_exchange_token=short)


def has_permissions(token: str) -> bool:
    """A person can untick some of them on Facebook's page."""
    rows = _read("me/permissions", token).get("data") or []
    granted = {row["permission"] for row in rows if row.get("status") == "granted"}
    return granted.issuperset(NEEDED)


def pages(token: str) -> list[Page]:
    """The Pages that the person allowed us to see."""
    found, query = [], {"fields": "id,name,tasks,access_token", "limit": 100}
    for _ in range(MAX_LISTS):
        body = _read("me/accounts", token, **query)
        for row in body.get("data") or []:
            problem = None
            if "CREATE_CONTENT" not in (row.get("tasks") or []) or not row.get(
                "access_token"
            ):
                problem = "You may not create posts on this Page."
            channel = Channel(PREFIX + row["id"], row["name"][:200], "Page", problem)
            found.append(Page(channel, row.get("access_token") or ""))
        paging = body.get("paging") or {}
        if not paging.get("next"):
            break
        query["after"] = paging["cursors"]["after"]
    return found


# Posting


def _kind(path: Path) -> str:
    """Files are saved without an ending, so their first bytes say what they are."""
    with path.open("rb") as file:
        start = file.read(12)
    if start[4:8] == b"ftyp":
        return "video/mp4"
    return "image/png" if start.startswith(b"\x89PNG") else "image/jpeg"


def _send_file(url: str, path: Path, kind: str, token: str, **about: str) -> str:
    # Our own name of the file: what the person called it may be private.
    name = f"{path.name}.{kind.split('/')[1]}"
    with path.open("rb") as file:
        return _ask(
            "POST",
            url,
            seconds=SECONDS_FOR_A_FILE,
            data=about | _signed(token),
            files={"source": (name, file, kind)},
        )["id"]


def create(page_id: str, token: str, text: str, files: list[Path]) -> str:
    """Posts it now. Returns our name of the post: ask state() what became of it."""
    page = page_id.removeprefix(PREFIX)
    kinds = [_kind(path) for path in files]
    try:
        if "video/mp4" in kinds:
            if len(files) > 1:
                raise Problem("Facebook takes one video, without other files.")
            url = f"{VIDEO_URL}/{page}/videos"
            made = _send_file(url, files[0], kinds[0], token, description=text)
            return PREFIX + VIDEO + made
        photos = []
        for path, kind in zip(files, kinds, strict=True):
            try:  # nobody can see it yet, so whatever goes wrong here is certain
                url = f"{URL}/{page}/photos"
                photos.append(_send_file(url, path, kind, token, published="false"))
            except (Unclear, KeyError):
                raise Problem(
                    "A picture could not be sent to Facebook.", temporary=True
                ) from None
        data = {"message": text} | {
            f"attached_media[{n}]": json.dumps({"media_fbid": photo})
            for n, photo in enumerate(photos)
        }
        made = _ask("POST", f"{URL}/{page}/feed", data=data | _signed(token))
        return PREFIX + made["id"]
    except KeyError:
        raise Unclear("no id") from None


def _address(link: object) -> str | None:
    """Of a post. Videos get only the part after the website."""
    link = str(link or "")
    link = f"https://www.facebook.com{link}" if link.startswith("/") else link
    return link if link.startswith("https://") and len(link) <= 500 else None


def state(external_id: str, token: str) -> State:
    made = external_id.removeprefix(PREFIX)
    if not made.startswith(VIDEO):
        # It had an ID, so it is there. Only its address is still missing.
        try:
            answer = _read(made, token, fields="permalink_url")
            link = _address(answer.get("permalink_url"))
        except Problem:
            link = None
        return State(True, url=link)
    answer = _read(made.removeprefix(VIDEO), token, fields="status,permalink_url")
    status = (answer.get("status") or {}).get("video_status")
    if status == "error":
        return State(False, error="Facebook could not use this video.")
    return State(status == "ready", url=_address(answer.get("permalink_url")))


# Numbers


def _reported(post_id: str, token: str) -> dict[Metric, int]:
    """Only what Facebook says. What it leaves out is not 0, but unknown."""
    values: dict[Metric, int | None] = {}
    try:
        post = _read(
            post_id,
            token,
            fields="shares,comments.limit(0).summary(true),"
            "reactions.limit(0).summary(true)",
        )
        for metric, name in ((Metric.LIKES, "reactions"), (Metric.COMMENTS, "comments")):
            summary = (post.get(name) or {}).get("summary") or {}
            values[metric] = summary.get("total_count")
        values[Metric.SHARES] = (post.get("shares") or {}).get("count")
    except SignInEnded:
        raise
    except Problem:
        pass  # the other numbers may still be there
    try:
        names = {"post_media_view": Metric.VIEWS, "post_clicks": Metric.CLICKS}
        answer = _read(f"{post_id}/insights", token, metric=",".join(names))
        for row in answer.get("data") or []:
            if row.get("name") in names and row.get("values"):
                values[names[row["name"]]] = row["values"][-1].get("value")
    except SignInEnded:
        raise
    except Problem:
        pass  # such as a Page with fewer than 100 likes
    return {metric: value for metric, value in values.items() if isinstance(value, int)}


def numbers(external_ids: list[str], token: str) -> dict[str, Numbers]:
    """Of text and pictures. Videos have other numbers, which are not built."""
    found = {}
    for external_id in external_ids:
        made = external_id.removeprefix(PREFIX)
        if not made.startswith(VIDEO) and (values := _reported(made, token)):
            found[external_id] = Numbers(values, utc_now())
    return found
