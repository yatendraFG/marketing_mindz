"""The days for which topics can be planned."""

from datetime import date, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import Company, Topic, TopicStatus
from app.tenancy import CompanySession


MONTH_IS_FULL = (
    "This month already has enough topics. Reject some first, or choose more topics"
    " for each week."
)


class Week(NamedTuple):
    """A week from Monday to Sunday, or the part of it that can be planned."""

    days: list[date]
    topics: int  # how many are wanted


def company_zone(db: CompanySession) -> ZoneInfo:
    name = db.scalar(select(Company.time_zone).where(Company.id == db.company_id))
    return ZoneInfo(name)


def company_today(db: CompanySession) -> date:
    """Today, where the company is."""
    return datetime.now(company_zone(db)).date()


def next_month(month: date) -> date:
    return (month.replace(day=1) + timedelta(days=32)).replace(day=1)


def weeks_of(month: date, today: date, per_week: int) -> list[Week]:
    """The weeks of this month, with only the days after today.

    A week that is not complete gets fewer topics, but at least one.
    """
    days: dict[tuple[int, int], list[date]] = {}
    day, end = max(month, today + timedelta(days=1)), next_month(month)
    while day < end:
        days.setdefault(day.isocalendar()[:2], []).append(day)
        day += timedelta(days=1)
    return [Week(week, -(-per_week * len(week) // 7)) for week in days.values()]


def open_weeks(
    db: CompanySession, month: date, today: date, per_week: int
) -> list[Week]:
    """The same, but only for the topics that a week still needs."""
    taken = db.scalars(
        select(Topic.planned_on).where(
            Topic.planned_on > today,
            Topic.planned_on >= month,
            Topic.planned_on < next_month(month),
            Topic.status != TopicStatus.REJECTED,
        )
    ).all()
    weeks = [
        Week(week.days, week.topics - sum(day in week.days for day in taken))
        for week in weeks_of(month, today, per_week)
    ]
    return [week for week in weeks if week.topics > 0]
