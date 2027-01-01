"""Searches the internet for research, with Tavily (1,000 free searches a month).

Only research_flow.py uses this, and only with the real AI. A search says what
the company does and where, and names competitors. It never has text from
documents, goals or other private facts.

Docs: https://docs.tavily.com/documentation/api-reference/endpoint/search
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from app.config import settings
from app.models import ResearchKind

URL = "https://api.tavily.com/search"
DAYS = {"week": 7, "month": 30, "quarter": 91}
RESULTS = 6  # of each search; one search costs one credit, whatever its results
MAX_QUERY = 300  # characters
MAX_TEXT = 1500  # characters of each page
SECONDS = 20


class SearchFailed(Exception):
    """The message is shown to the user."""


class Search(NamedTuple):
    query: str
    since: date | None = None  # only news from this day on


def _words(*parts: str | None) -> str:
    return " ".join(" ".join(part.split()) for part in parts if part)[:MAX_QUERY]


def searches_for(
    kind: ResearchKind, facts: dict[str, Any], today: date
) -> list[Search]:
    """What to look for. Each one costs a credit."""
    subject = facts.get("category") or facts.get("industry")
    place = facts.get("location")
    since = today - timedelta(days=DAYS.get(facts.get("period"), 91))
    if kind is ResearchKind.MARKET:
        ahead = today + timedelta(days=DAYS[facts["period"]])
        months = " ".join(dict.fromkeys(f"{day:%B %Y}" for day in (today, ahead)))
        return [
            Search(_words(subject, "market trends", str(today.year), place)),
            Search(_words(subject, "industry news", place), since),
            Search(_words(subject, "new products innovation"), since),
            Search(_words("festivals and events", months, place, "for", subject)),
            Search(_words(subject, "customer demand prices", place), since),
        ]
    if kind is ResearchKind.COMPETITOR:
        name = f'"{facts["competitor"]}"'
        return [
            Search(_words(name, subject, place)),
            Search(_words(name, "news launch"), since),
            Search(_words(name, "products services offers", place)),
        ]
    products = [product["name"] for product in facts.get("products") or []][:2]
    return [
        Search(_words("best", subject, "companies in", place or "the market")),
        Search(_words("top brands", *products, place)),
    ]


def _day(text: str | None) -> str | None:
    try:
        return parsedate_to_datetime(text).date().isoformat() if text else None
    except ValueError:
        return None


def _explain(status: int) -> str:
    if status == 401:
        return "Tavily does not accept the API key. Check TAVILY_API_KEY in .env."
    if status in (432, 433):
        return "The free internet searches of this month are used up."
    return "The internet search has a problem at the moment. Please try again later."


def _ask(search: Search) -> list[dict[str, Any]]:
    import httpx

    body = {
        "query": search.query,
        "topic": "news" if search.since else "general",
        "search_depth": "basic",
        "max_results": RESULTS,
        "include_published_date": True,
    }
    if search.since:
        body["start_date"] = search.since.isoformat()
    key = settings.tavily_api_key.get_secret_value()
    headers = {"Authorization": f"Bearer {key}"}
    try:
        response = httpx.post(URL, json=body, headers=headers, timeout=SECONDS)
        status = response.status_code
        found = response.json()["results"] if status == 200 else []
    except (httpx.HTTPError, ValueError, KeyError):
        raise SearchFailed(_explain(500)) from None
    if status != 200:
        raise SearchFailed(_explain(status))
    return found


def find(
    kind: ResearchKind, facts: dict[str, Any], today: date
) -> list[dict[str, Any]]:
    """Public pages with their address and day, each one once."""
    if not settings.tavily_api_key.get_secret_value():
        raise SearchFailed(
            "The internet search is not connected yet. Enter TAVILY_API_KEY in .env."
        )
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(_ask, searches_for(kind, facts, today)))
    pages: dict[str, dict[str, Any]] = {}
    for found in answers:
        for page in found:
            url = page.get("url") or ""
            if urlsplit(url).scheme not in ("http", "https") or len(url) > 500:
                continue
            pages.setdefault(
                url,
                {
                    "url": url,
                    "title": (page.get("title") or url)[:200],
                    "published_on": _day(page.get("published_date")),
                    "text": (page.get("content") or "")[:MAX_TEXT],
                },
            )
    return list(pages.values())
