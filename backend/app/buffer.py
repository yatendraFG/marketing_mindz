"""Posts on real Facebook Pages and Instagram accounts, through Buffer's web API.

Only social.py uses this. The accounts are connected on buffer.com, where a person
signs in at Facebook or Instagram. MarketMind never sees a password.

Each company signs in to its own Buffer account: see buffer_login.py. The key in .env
belongs to one Buffer account, so only one company may use it (BUFFER_COMPANY_ID).
Otherwise another company could post on these pages.

Checked on 2027-01-01: https://developers.buffer.com/reference.html
"""

import base64
import time
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from app.config import settings
from app.models import Metric, Platform

URL = "https://api.buffer.com"
UPLOAD_URL = "https://uploads.buffer.com/uploads"
SECONDS = 30
SECONDS_FOR_A_FILE = 180
SECONDS_TO_PREPARE = 120  # Buffer looks at a video before it can be used
MAX_POSTS_AT_ONCE = 20  # the API allows 30 questions in one request
SERVICES = {Platform.FACEBOOK: "facebook", Platform.INSTAGRAM: "instagram"}
# These only get a reminder on a phone, and cannot be posted to by a program.
NEED_A_PERSON = {("instagram", "profile"), ("facebook", "group")}
KINDS = {
    "page": "Page",
    "group": "Group",
    "business": "business account",
    "profile": "personal account",
    "account": "account",
}
# The first one that is there counts. "likes" of Facebook leaves out the hearts.
METRICS = {
    Metric.VIEWS: ("views", "impressions"),
    Metric.LIKES: ("reactions",),
    Metric.COMMENTS: ("comments",),
    Metric.SHARES: ("shares",),
    Metric.SAVES: ("saves",),
    Metric.CLICKS: ("clicks",),
}
CHANNEL = "id name displayName service type isDisconnected isLocked organizationId"
CREATE = """mutation Create($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status externalLink } }
    ... on MutationError { message }
  }
}"""
# With these answers, Buffer looked at the post and did not take it.
REFUSED = {
    "InvalidInputError",
    "NotFoundError",
    "UnauthorizedError",
    "LimitReachedError",
}


class BufferProblem(Exception):
    """Buffer certainly did nothing. The message is shown to the user."""

    def __init__(self, message: str, *, temporary: bool = False) -> None:
        super().__init__(message)
        self.temporary = temporary


class Unclear(Exception):
    """Nobody knows whether Buffer did it."""


class Access(NamedTuple):
    """What one company shows to Buffer with every question."""

    token: str
    is_signed_in: bool = False  # False: the key in .env


class Channel(NamedTuple):
    id: str
    name: str
    kind: str
    problem: str | None  # why it cannot be used
    organization: str


class State(NamedTuple):
    """What became of a post. Neither sent nor error: Buffer is still busy."""

    is_sent: bool
    url: str | None = None
    error: str | None = None
    needs_person: bool = False  # it can still go out at Buffer


class Numbers(NamedTuple):
    values: dict[Metric, int]
    measured_at: datetime


def check_company(company_id: int) -> None:
    if not settings.buffer_api_key.get_secret_value():
        raise BufferProblem("Buffer is not connected yet. Enter BUFFER_API_KEY in .env.")
    if settings.buffer_company_id is None:
        raise BufferProblem(
            "It is not decided which company may use the Buffer account. If it is"
            f" yours, enter BUFFER_COMPANY_ID={company_id} in .env."
        )
    if settings.buffer_company_id != company_id:
        raise BufferProblem("Real accounts are not available for your company yet.")


def _headers(access: Access) -> dict[str, str]:
    return {"Authorization": f"Bearer {access.token}"}


def _refusal(access: Access, status: int, code: str) -> BufferProblem | None:
    """None: it is not certain that nothing happened."""
    if access.is_signed_in and (
        status in (401, 403) or code in ("UNAUTHORIZED", "FORBIDDEN")
    ):
        return BufferProblem(
            "Buffer does not accept the sign-in any more. Open Accounts, and sign in"
            " to Buffer again."
        )
    if status == 401 or code == "UNAUTHORIZED":
        return BufferProblem(
            "Buffer does not accept the API key. Check BUFFER_API_KEY in .env."
        )
    if status == 403 or code == "FORBIDDEN":
        return BufferProblem(
            "The Buffer API key may not do this. Create a key with all permissions."
        )
    if status == 429 or code == "RATE_LIMIT_EXCEEDED":
        return BufferProblem("The limit of Buffer is reached for now.", temporary=True)
    if code == "NOT_FOUND":
        return BufferProblem("Buffer does not know this account or post any more.")
    if code == "GRAPHQL_VALIDATION_FAILED" or code == "BAD_USER_INPUT" or status == 400:
        return BufferProblem("Buffer did not understand the request.")
    return None


def _ask(
    access: Access, query: str, variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    import httpx  # not needed while the accounts are mocks

    try:
        response = httpx.post(
            URL,
            json={"query": query, "variables": variables or {}},
            headers=_headers(access),
            timeout=SECONDS,
        )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise BufferProblem(
            "Buffer could not be reached. Is the internet on?", temporary=True
        ) from None
    except httpx.HTTPError as error:
        raise Unclear(type(error).__name__) from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    body = body if isinstance(body, dict) else {}
    errors = body.get("errors") or []
    code = str(((errors[0].get("extensions") or {}).get("code")) or "") if errors else ""
    data = body.get("data")
    # An empty list is an answer too. There can be warnings beside an answer.
    if (
        response.status_code == 200
        and data
        and any(value is not None for value in data.values())
    ):
        return data
    raise _refusal(access, response.status_code, code) or Unclear(
        f"{response.status_code} {code}"
    )


def _read(
    access: Access, query: str, variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A question that changes nothing, so a strange answer does no harm."""
    try:
        return _ask(access, query, variables)
    except Unclear:
        raise BufferProblem(
            "Buffer has a problem at the moment. Please try again later.",
            temporary=True,
        ) from None


def _channel(row: dict[str, Any]) -> Channel:
    service, kind = row["service"], row["type"]
    problem = None
    if (service, kind) in NEED_A_PERSON:
        problem = (
            "This is a personal account. Change it to a business or creator account"
            " in the Instagram app, and connect it again on buffer.com."
            if service == "instagram"
            else "Facebook does not allow programs to post in groups. Use a Page."
        )
    elif row["isDisconnected"]:
        problem = "Buffer lost the connection. Connect it again on buffer.com."
    elif row["isLocked"]:
        problem = "Buffer has locked this account, such as over the limit of the plan."
    return Channel(
        row["id"],
        (row.get("displayName") or row["name"])[:200],
        KINDS.get(kind, kind),
        problem,
        row["organizationId"],
    )


def channels(access: Access, platform: Platform) -> list[Channel]:
    data = _read(access, "query { account { organizations { id } } }")
    found = []
    for organization in data["account"]["organizations"]:
        rows = _read(
            access,
            "query Channels($input: ChannelsInput!) { channels(input: $input)"
            f" {{ {CHANNEL} }} }}",
            {"input": {"organizationId": organization["id"]}},
        )["channels"]
        found += [_channel(r) for r in rows if r["service"] == SERVICES[platform]]
    return found


def channel(access: Access, platform: Platform, channel_id: str) -> Channel:
    """One that can be used right now."""
    for found in channels(access, platform):
        if found.id == channel_id:
            if found.problem:
                raise BufferProblem(found.problem)
            return found
    raise BufferProblem("This account is not connected on buffer.com any more.")


def _ending(path: Path) -> str:
    """Files are saved without one, so their first bytes say what they are."""
    with path.open("rb") as file:
        start = file.read(12)
    if start[4:8] == b"ftyp":
        return "mp4"
    return "png" if start.startswith(b"\x89PNG") else "jpg"


def _upload(access: Access, path: Path, organization: str) -> str:
    """Returns the ID of the file at Buffer, when it can be used."""
    import httpx

    def encoded(text: str) -> str:
        return base64.b64encode(text.encode()).decode()

    # Our own name of the file: what the person called it may be private.
    name = f"{path.name}.{_ending(path)}"
    about = f"filename {encoded(name)},organizationId {encoded(organization)}"
    try:
        response = httpx.post(
            UPLOAD_URL,
            content=path.read_bytes(),
            headers=_headers(access)
            | {
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(path.stat().st_size),
                "Upload-Metadata": about,
            },
            timeout=httpx.Timeout(SECONDS_FOR_A_FILE, connect=SECONDS),
        )
        status = response.status_code
        body = response.json() if status in (200, 201) else {}
    except (httpx.HTTPError, ValueError):
        status, body = 503, {}
    # A file alone is not a post, so whatever goes wrong here is certain.
    if "id" not in body:
        if status in (413, 415, 422):
            raise BufferProblem("Buffer does not accept this picture or video.")
        raise _refusal(access, status, "") or BufferProblem(
            "A picture or video could not be sent to Buffer.", temporary=True
        )
    ends, pause, state = time.monotonic() + SECONDS_TO_PREPARE, 5, body.get("status")
    while state == "processing":
        if time.monotonic() + pause > ends:
            raise BufferProblem(
                "Buffer needed too long to prepare the picture or video.", temporary=True
            )
        time.sleep(pause)
        pause *= 2
        nodes = _read(
            access,
            "query Assets($input: AssetsInput!) { assets(input: $input)"
            " { edges { node { id status } } } }",
            {"input": {"organizationId": organization, "ids": [body["id"]]}},
        )["assets"]["edges"]
        state = nodes[0]["node"]["status"] if nodes else "failed"
    if state != "ready":
        raise BufferProblem("Buffer could not use this picture or video.")
    return body["id"]


def create(
    access: Access, platform: Platform, channel_id: str, text: str, files: list[Path]
) -> str:
    """Posts it now. Returns the ID at Buffer, while the post is still on its way."""
    target = channel(access, platform, channel_id)
    assets = []
    for path in files:
        kind = "video" if _ending(path) == "mp4" else "image"
        assets.append({kind: {"id": _upload(access, path, target.organization)}})
    about = {"type": "post"}
    if platform is Platform.INSTAGRAM:
        about["shouldShareToFeed"] = True
    answer = _ask(
        access,
        CREATE,
        {
            "input": {
                "channelId": channel_id,
                "text": text,
                "schedulingType": "automatic",
                "mode": "shareNow",
                "assets": assets,
                "metadata": {SERVICES[platform]: about},
            }
        },
    )["createPost"]
    if answer["__typename"] == "PostActionSuccess":
        return answer["post"]["id"]
    if answer["__typename"] in REFUSED:
        raise BufferProblem(f"Buffer did not accept it: {answer.get('message')}"[:500])
    raise Unclear(answer["__typename"])


def state(access: Access, post_id: str) -> State:
    post = _read(
        access,
        "query Post($input: PostInput!) { post(input: $input)"
        " { status externalLink error { message } } }",
        {"input": {"id": post_id}},
    )["post"]
    status = post["status"]
    if status == "error":
        message = (post.get("error") or {}).get("message") or "no reason was given"
        return State(False, error=f"The platform did not accept it: {message}"[:500])
    if status in ("draft", "needs_approval"):
        text = "Buffer keeps this post for an approval. Decide about it on buffer.com."
        return State(False, error=text, needs_person=True)
    link = post.get("externalLink") or ""
    url = link if link.startswith("https://") and len(link) <= 500 else None
    return State(status == "sent", url=url)


def numbers(access: Access, post_ids: list[str]) -> dict[str, Numbers]:
    """Only posts that the platform reported about. Buffer asks it once a day.

    Buffer also says 0 when the platform gave no number for something.
    """
    ids = post_ids[:MAX_POSTS_AT_ONCE]
    names = [f"$i{n}: PostInput!" for n in range(len(ids))]
    parts = [
        f"p{n}: post(input: $i{n}) {{ metricsUpdatedAt metrics {{ type value }} }}"
        for n in range(len(ids))
    ]
    data = _read(
        access,
        f"query Numbers({', '.join(names)}) {{ {' '.join(parts)} }}",
        {f"i{n}": {"id": post_id} for n, post_id in enumerate(ids)},
    )
    found = {}
    for n, post_id in enumerate(ids):
        post = data.get(f"p{n}")
        if not post or not post.get("metrics") or not post.get("metricsUpdatedAt"):
            continue
        given = {row["type"]: row["value"] for row in post["metrics"]}
        values = {
            metric: round(next(given[name] for name in options if name in given))
            for metric, options in METRICS.items()
            if any(name in given for name in options)
        }
        found[post_id] = Numbers(values, datetime.fromisoformat(post["metricsUpdatedAt"]))
    return found
