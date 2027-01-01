"""What the company's own numbers say about each week, month or quarter.

Plain arithmetic, without AI. Only complete periods are compared. What is missing
stays missing: it is never 0 and never guessed.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, NamedTuple

from sqlalchemy import select

from app.models import Better, BusinessMetric, BusinessPoint, How, ResearchPeriod
from app.tenancy import CompanySession

P = ResearchPeriod
SHOWN = {P.WEEK: 13, P.MONTH: 13, P.QUARTER: 9}  # periods: a year, or two
IMPORTANT = 10  # percent
MAX_GROUPS = 5
# A shop can be closed on the last days of a period. By how many days a number
# stands for, and for each period.
CLOSED = {P.WEEK: 2, P.MONTH: 3, P.QUARTER: 3}
STEPS = ((80, "quarter", 91), (25, "month", 30), (6, "week", 6), (0, "day", 0))
ORDER = ("day", "week", "month", "quarter")


def start_of(day: date, period: ResearchPeriod) -> date:
    if period is P.WEEK:
        return day - timedelta(days=day.weekday())
    month = day.month if period is P.MONTH else (day.month - 1) // 3 * 3 + 1
    return date(day.year, month, 1)


def after(start: date, period: ResearchPeriod, count: int = 1) -> date:
    """The start of a later period, or with a negative count an earlier one."""
    if period is P.WEEK:
        return start + timedelta(weeks=count)
    months = start.year * 12 + start.month - 1 + count * (1 if period is P.MONTH else 3)
    return date(months // 12, months % 12 + 1, 1)


def name_of(start: date, period: ResearchPeriod) -> str:
    if period is P.WEEK:
        return f"Week of {start.day} {start:%B %Y}"
    if period is P.MONTH:
        return f"{start:%B %Y}"
    return f"Quarter {(start.month + 2) // 3} of {start.year}"


class Point(NamedTuple):
    day: date
    group: str | None
    total: float
    cells: int


def _step(days: list[date]) -> tuple[str, int]:
    """How much time one number stands for: a day, a week, a month or a quarter."""
    gaps = sorted((b - a).days for a, b in zip(days, days[1:], strict=False))
    usual = gaps[len(gaps) // 2] if gaps else 0
    return next((name, length) for least, name, length in STEPS if usual >= least)


def _value(points: list[Point], how: How) -> float | None:
    count = sum(point.cells for point in points)
    if not count:
        return None
    total = sum(point.total for point in points)
    return round(total / count if how is How.AVERAGE else total, 4)


def _percent(new: float | None, old: float | None) -> float | None:
    if new is None or old is None or old <= 0:
        return None
    return round((new - old) / old * 100, 1)


def _streak(values: list[float | None]) -> int:
    """How often in a row it went up (positive) or down (negative), until now."""
    count = 0
    for new, old in zip(values[::-1], values[-2::-1], strict=False):
        if new is None or old is None or new == old:
            break
        step = 1 if new > old else -1
        if count * step < 0:
            break
        count += step
    return count


def _groups(new: list[Point], old: list[Point], how: How) -> list[dict[str, Any]]:
    """The groups that changed most, such as products."""
    found = []
    for name in {point.group for point in [*new, *old] if point.group}:
        values = [
            _value([point for point in points if point.group == name], how)
            for points in (new, old)
        ]
        # A total without any row is 0: nothing was sold. An average is unknown.
        if how is How.TOTAL:
            values = [value or 0.0 for value in values]
        if None not in values and values[0] != values[1]:
            found.append(
                {
                    "name": name,
                    "current": values[0],
                    "previous": values[1],
                    "change": round(values[0] - values[1], 4),
                    "percent": _percent(*values),
                }
            )
    found.sort(key=lambda group: (-abs(group["change"]), group["name"]))
    return found[:MAX_GROUPS]


def analyse(
    points: list[Point], how: How, better: Better, period: ResearchPeriod, today: date
) -> dict[str, Any]:
    """One metric. `notes` say in words what cannot be said, and why."""
    days = sorted({point.day for point in points})
    step, length = _step(days)
    result: dict[str, Any] = {
        "step": step,
        "first_day": days[0],
        "last_day": days[-1],
        "points": [],
        "current": None,
        "previous": None,
        "change": None,
        "percent": None,
        "last_year_percent": None,
        "streak": 0,
        "is_important": False,
        "is_good": None,
        "groups": [],
        "notes": [],
    }
    notes = result["notes"]
    if ORDER.index(step) > ORDER.index(period.value):
        notes.append(
            f"There is one number for each {step}, so there is no view for each {period}."
        )
        return result

    in_period: dict[date, list[Point]] = defaultdict(list)
    for point in points:
        in_period[start_of(point.day, period)].append(point)
    spare = timedelta(days=max(length, CLOSED[period]))

    def is_complete(start: date) -> bool:
        end = after(start, period) - timedelta(days=1)
        return end < today and days[0] <= start + spare and end <= days[-1] + spare

    last = start_of(days[-1], period)
    starts = [after(last, period, -back) for back in range(SHOWN[period])][::-1]
    starts = [start for start in starts if start >= start_of(days[0], period)]
    result["points"] = [
        {
            "start": start,
            "name": name_of(start, period),
            "value": _value(in_period.get(start, []), how),
            "is_complete": is_complete(start),
        }
        for start in starts
    ]
    complete = [
        point
        for point in result["points"]
        if point["is_complete"] and point["value"] is not None
    ]
    if not complete:
        notes.append(f"There is no complete {period} yet, so nothing can be compared.")
        return result
    newest = complete[-1]
    start, before = newest["start"], after(newest["start"], period, -1)
    current = newest["value"]
    previous = next((p["value"] for p in complete if p["start"] == before), None)
    result |= {"current": newest, "previous": previous}
    if start < after(start_of(today, period), period, -1):
        notes.append(
            f"The newest complete {period} is {newest['name']}. Add newer numbers to"
            " see what happened since then."
        )
    if previous is None:
        notes.append(
            f"There is only one complete {period}. A comparison needs two."
            if len(complete) == 1
            else f"The {period} before {newest['name']} has no numbers to compare with."
        )
        return result
    change = round(current - previous, 4)
    percent = _percent(current, previous)
    year_ago = after(start, period, {P.WEEK: -52, P.MONTH: -12, P.QUARTER: -4}[period])
    if is_complete(year_ago):
        then = _value(in_period.get(year_ago, []), how)
        result["last_year_percent"] = _percent(current, then)
    # A period without numbers in between ends the trend.
    values = [p["value"] for p in result["points"] if p["start"] <= start]
    if not is_complete(result["points"][0]["start"]):
        values = values[1:]
    result |= {
        "change": change,
        "percent": percent,
        "streak": _streak(values),
        "is_important": percent is not None and abs(percent) >= IMPORTANT,
        "is_good": None
        if better is Better.NEITHER or not change
        else (change > 0) == (better is Better.MORE),
        "groups": _groups(in_period[start], in_period[before], how),
    }
    if len(complete) < 3:
        notes.append(
            f"Only two complete {period}s. They can be compared, but a trend needs"
            " at least three."
        )
    if step == "day":
        filled = [len({p.day for p in in_period[one]}) for one in (start, before)]
        if min(filled) < 0.8 * max(filled):
            notes.append(
                f"{newest['name']} has numbers for {filled[0]} days, and the {period}"
                f" before for {filled[1]}. That can explain a part of the difference."
            )
    if step == "week" and period is P.MONTH:
        notes.append(
            "There is one number for each week. Some months have five of them and"
            " others four, which makes a difference."
        )
    return result


def numbers(
    db: CompanySession, period: ResearchPeriod, today: date
) -> list[dict[str, Any]]:
    """Every metric of this company, the biggest changes first."""
    points: dict[int, list[Point]] = defaultdict(list)
    for row in db.execute(
        select(
            BusinessPoint.metric_id,
            BusinessPoint.day,
            BusinessPoint.group_name,
            BusinessPoint.total,
            BusinessPoint.cells,
        )
    ):
        points[row.metric_id].append(
            Point(row.day, row.group_name, float(row.total), row.cells)
        )
    found = [
        {"id": metric.id, "name": metric.name, "how": metric.how, "better": metric.better}
        | analyse(points[metric.id], metric.how, metric.better, period, today)
        for metric in db.scalars(select(BusinessMetric).order_by(BusinessMetric.id))
        if points[metric.id]
    ]
    return sorted(found, key=lambda metric: -abs(metric["percent"] or 0))


def _plain(value: float | None) -> str | None:
    """Without thousands signs, so that the AI repeats it exactly."""
    return None if value is None else f"{value:.2f}".rstrip("0").rstrip(".")


def for_ai(metrics: list[dict[str, Any]], period: ResearchPeriod) -> list[dict[str, Any]]:
    """Only comparisons that are really there."""
    return [
        {
            "id": f"number-{metric['id']}",
            "name": metric["name"],
            "what": "average" if metric["how"] is How.AVERAGE else "total",
            "wanted": metric["better"].value,
            "period": metric["current"]["name"],
            "value": _plain(metric["current"]["value"]),
            f"{period}_before": _plain(metric["previous"]),
            "change_in_percent": _plain(metric["percent"]),
            "change_in_percent_since_last_year": _plain(metric["last_year_percent"]),
            "times_in_a_row": metric["streak"],
            "biggest_changes": [
                {
                    "name": group["name"],
                    "value": _plain(group["current"]),
                    f"{period}_before": _plain(group["previous"]),
                }
                for group in metric["groups"]
            ],
            "limits": " ".join(metric["notes"]),
        }
        for metric in metrics
        if metric["change"] is not None
    ]
