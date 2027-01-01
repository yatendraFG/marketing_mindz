"""The arithmetic of business reports, without the database."""

from datetime import date, timedelta

import pytest

from app.business_numbers import Point, after, analyse, for_ai, name_of, start_of
from app.models import Better, How, ResearchPeriod

W, M, Q = ResearchPeriod
TODAY = date(2026, 12, 15)


def daily(first, last, value=1.0, group=None):
    days = (last - first).days + 1
    return [Point(first + timedelta(days=n), group, value, 1) for n in range(days)]


def monthly(*values, first=date(2026, 1, 1)):
    """One number for each month. None: that month is not in the table."""
    return [
        Point(after(first, M, n), None, value, 1)
        for n, value in enumerate(values)
        if value is not None
    ]


def look(points, period=M, how=How.TOTAL, better=Better.MORE, today=TODAY):
    return analyse(points, how, better, period, today)


def test_periods():
    assert start_of(date(2026, 12, 15), W) == date(2026, 12, 14)
    assert start_of(date(2026, 12, 15), Q) == date(2026, 10, 1)
    assert after(date(2026, 1, 1), M, -1) == date(2025, 12, 1)
    assert after(date(2026, 10, 1), Q) == date(2027, 1, 1)
    assert name_of(date(2026, 10, 1), Q) == "Quarter 4 of 2026"
    assert name_of(date(2026, 12, 7), W) == "Week of 7 December 2026"


def test_the_running_month_is_never_compared():
    points = daily(date(2026, 10, 1), date(2026, 11, 30), 10.0)
    points += daily(date(2026, 12, 1), TODAY, 10.0)
    found = look(points)
    assert [p["is_complete"] for p in found["points"]] == [True, True, False]
    assert found["current"]["name"] == "November 2026"
    assert (found["current"]["value"], found["previous"]) == (300, 310)
    assert found["percent"] == -3.2
    assert (found["is_good"], found["is_important"]) == (False, False)
    assert "a trend needs at least three" in found["notes"][0]


def test_a_month_that_began_in_the_middle_is_not_complete():
    found = look(daily(date(2026, 10, 20), date(2026, 11, 30)))
    assert [p["is_complete"] for p in found["points"]] == [False, True]
    assert found["change"] is None
    assert "only one complete month" in found["notes"][0]


def test_a_trend():
    found = look(monthly(*[None] * 7, 100, 110, 121, 150))
    assert (found["step"], found["streak"], found["percent"]) == ("month", 3, 24.0)
    assert found["is_important"] and found["is_good"]
    assert found["notes"] == []
    falling = look(monthly(*[None] * 7, 100, 110, 90, 80), better=Better.LESS)
    assert (falling["streak"], falling["is_good"]) == (-2, True)
    assert look(monthly(1, 2), better=Better.NEITHER)["is_good"] is None


def test_a_missing_month_is_not_zero():
    found = look(monthly(*[None] * 6, 100, 110, None, 120, 130))
    values = [p["value"] for p in found["points"]]
    assert values == [100, 110, None, 120, 130]
    assert found["streak"] == 1  # nobody knows what happened before
    gap = look(monthly(*[None] * 7, 100, 110, None, 130))
    assert gap["change"] is None
    assert gap["notes"] == ["The month before November 2026 has no numbers to compare with."]


def test_old_numbers_are_called_old():
    found = look(monthly(100, 110, 120))
    assert found["current"]["name"] == "March 2026"
    assert "The newest complete month is March 2026" in found["notes"][0]


def test_monthly_numbers_have_no_weeks():
    found = look(monthly(1, 2, 3), W)
    assert (found["points"], found["current"]) == ([], None)
    assert found["notes"] == [
        "There is one number for each month, so there is no view for each week."
    ]
    assert look(monthly(*range(1, 10)), Q)["current"]["value"] == 7 + 8 + 9


def test_percent_needs_something_to_compare_with():
    found = look(monthly(*[None] * 9, 0, 50))
    assert (found["change"], found["percent"]) == (50, None)
    assert look(monthly(*[None] * 9, -20, 50))["percent"] is None


def test_last_year():
    found = look(monthly(*range(100, 123), first=date(2025, 1, 1)))
    assert found["current"]["name"] == "November 2026"
    assert found["last_year_percent"] == 10.9  # 122 and 110
    assert len(found["points"]) == 13


def test_an_average_is_not_added_up():
    points = [
        Point(date(2026, 10, 1), None, 9.0, 2),  # 4 and 5
        Point(date(2026, 10, 31), None, 3.0, 1),
        Point(date(2026, 11, 1), None, 5.0, 1),
        Point(date(2026, 11, 30), None, 5.0, 1),
    ]
    found = look(points, how=How.AVERAGE)
    assert (found["previous"], found["current"]["value"]) == (4, 5)


def test_what_changed_most():
    october, november = date(2026, 10, 1), date(2026, 11, 1)
    values = {"Bread": (100, 40), "Cake": (50, 60), "New": (None, 30), "Same": (5, 5)}
    points = [
        Point(day, name, value, 1)
        for name, both in values.items()
        for day, value in zip((october, november), both, strict=True)
        if value is not None
    ]
    groups = look(points)["groups"]
    assert [(g["name"], g["change"], g["percent"]) for g in groups] == [
        ("Bread", -60, -60.0),
        ("New", 30, None),
        ("Cake", 10, 20.0),
    ]


def test_days_that_are_missing_are_mentioned():
    points = daily(date(2026, 10, 1), date(2026, 10, 31))
    points += daily(date(2026, 11, 1), date(2026, 11, 4))
    points += daily(date(2026, 11, 20), date(2026, 11, 30))
    notes = " ".join(look(points)["notes"])
    assert "November 2026 has numbers for 15 days, and the month before for 31" in notes


def test_weekly_numbers():
    points = [Point(date(2026, 9, 7) + timedelta(weeks=n), None, 10 + n, 1) for n in range(14)]
    found = look(points, W)
    assert (found["step"], found["current"]["name"]) == ("week", "Week of 7 December 2026")
    assert found["streak"] == 12
    assert "Some months have five" in " ".join(look(points, M)["notes"])


@pytest.mark.parametrize("period", [W, M, Q])
def test_one_row_is_enough_to_not_crash(period):
    found = look([Point(date(2026, 11, 3), None, 5, 1)], period)
    assert found["change"] is None
    assert found["notes"]


def test_the_ai_gets_only_real_comparisons():
    metric = {"id": 7, "name": "Sales", "how": How.TOTAL, "better": Better.MORE}
    full = metric | look(monthly(*[None] * 8, 100, 110.5, 1234567.25))
    alone = metric | look(monthly(*[None] * 10, 5))
    [fact] = for_ai([full, alone], M)
    assert fact["id"] == "number-7"
    assert (fact["value"], fact["month_before"]) == ("1234567.25", "110.5")
    assert fact["times_in_a_row"] == 2
