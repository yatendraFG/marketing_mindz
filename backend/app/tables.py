"""Reads business numbers out of a table: a CSV file, or the first sheet with data.

The backend runs this file as a separate program for every table, for the same
reasons as extraction.py:

    python -m app.tables <path> <csv or xlsx> <today> [<choices as JSON>]

Without choices it only says what is in the table, so that a person can choose.
With them, it adds up the chosen columns for each day. The answer is one JSON object.
Cells that are empty or cannot be read are left out, and never become 0.
"""

import csv
import io
import json
import logging
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.extraction import UnreadableFile, _cell, _clean, _decode

MAX_ROWS = 50_000
MAX_COLUMNS = 30
MAX_POINTS = 20_000
MAX_NUMBER = Decimal(10) ** 15
FIRST_YEAR = 2000
MOSTLY = 0.8  # of the filled cells must fit, for a column to be a date or number
EXAMPLES = 3

_MONTHS = {
    name: number
    for number, name in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1
    )
}
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?(?:[T ]\d.*)?")
_SHORT = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?: \d.*)?")
_NAMED = re.compile(r"(?:(\d{1,2})[ -])?([A-Za-z]{3,9})\.?[ ,-]+(\d{4}|\d{2})")
_NAMED_FIRST = re.compile(r"([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})")
_CURRENCY = re.compile(r"(?i)(?:₹|\$|€|£|\brs\.?|\binr\b|\busd\b|\beur\b|\bgbp\b|%|/-)")


def _text(value) -> str:
    """Without invisible characters, which Word and Excel files cannot hold."""
    return _clean(_cell(value))


def _year(text: str) -> int:
    return int(text) + (2000 if len(text) == 2 else 0)


def _day(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day) if year >= FIRST_YEAR else None
    except ValueError:
        return None


def day_of(value, day_first: bool = True) -> date | None:
    """A month without a day counts as its first day."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value if value.year >= FIRST_YEAR else None
    text = _cell(value)
    if found := _ISO.fullmatch(text):
        return _day(int(found[1]), int(found[2]), int(found[3] or 1))
    if found := _SHORT.fullmatch(text):
        first, second = int(found[1]), int(found[2])
        day, month = (first, second) if day_first else (second, first)
        return _day(_year(found[3]), month, day)
    if found := _NAMED.fullmatch(text):
        month = _MONTHS.get(found[2][:3].lower())
        return month and _day(_year(found[3]), month, int(found[1] or 1))
    if found := _NAMED_FIRST.fullmatch(text):
        month = _MONTHS.get(found[1][:3].lower())
        return month and _day(int(found[3]), month, int(found[2]))
    return None


def number_of(value) -> Decimal | None:
    """ "₹ 1,00,000.50", "1.000,50", "(500)" and "12%" are numbers too."""
    if value is None or isinstance(value, bool | date):
        return None
    if isinstance(value, int | float):
        text = str(value)
    else:
        text = _CURRENCY.sub("", str(value)).replace("\u2212", "-")
        text = re.sub(r"[\s\u00a0']", "", text)
        if text.startswith("(") and text.endswith(")"):
            text = f"-{text[1:-1]}"
        if "," in text and "." in text:
            comma_last = text.rfind(",") > text.rfind(".")
            text = text.replace("." if comma_last else ",", "").replace(",", ".")
        elif "," in text:
            groups = re.fullmatch(r"[+-]?[1-9]\d{0,2}(,\d{2,3})*,\d{3}", text)
            text = text.replace(",", "" if groups else ".")
        if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", text):
            return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() and abs(number) < MAX_NUMBER else None


def _delimiter(text: str) -> str:
    """The sign that cuts most of the first lines into equally many cells. Python's
    own guess takes the comma of 1.200,50 for it."""

    def fits(sign: str) -> tuple[int, int]:
        lines = csv.reader(io.StringIO(text, newline=""), delimiter=sign)
        sizes = Counter(len(row) for row, _ in zip(lines, range(100), strict=False))
        return max(((n, size) for size, n in sizes.items() if size > 1), default=(0, 0))

    return max(",;\t|", key=fits)


def _csv_rows(path: str) -> Iterator[list]:
    text = _decode(path)
    yield from csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))


def _xlsx_rows(path: str) -> Iterator[list]:
    from openpyxl import load_workbook

    with open(path, "rb") as file:
        for sheet in load_workbook(file, read_only=True, data_only=True).worksheets:
            empty = True
            for row in sheet.iter_rows(values_only=True):
                if any(_cell(value) for value in row):
                    empty = False
                    yield list(row)
            if not empty:
                return


def read(path: str, kind: str) -> tuple[list[str], list[list]]:
    """The names of the columns, and the rows below them."""
    rows = _csv_rows(path) if kind == "csv" else _xlsx_rows(path)
    names, found = None, []
    for row in rows:
        filled = sum(bool(_cell(value)) for value in row)
        if names is None:
            if filled >= 2:  # lines above it are a title of the table
                names = [_text(value)[:200] for value in row[:MAX_COLUMNS]]
            continue
        if filled:
            found.append(list(row[: len(names)]))
            if len(found) > MAX_ROWS:
                raise UnreadableFile(
                    f"This table has more than {MAX_ROWS:,} rows. Split it up."
                )
    if not found:
        raise UnreadableFile(
            "No table was found. The first row must have the names of the columns,"
            " such as Date and Sales."
        )
    return names, found


def _cells(rows: list[list], column: int) -> Iterator[Any]:
    for row in rows:
        if column < len(row) and _cell(row[column]):
            yield row[column]


def _day_first(values: Iterable) -> bool | None:
    """Whether 3/4 is 3 April. None: the table does not show it."""
    known = None
    for value in values:
        if isinstance(value, str) and (found := _SHORT.fullmatch(_cell(value))):
            if int(found[1]) > 12:
                return True
            if int(found[2]) > 12:
                return False
            known = known or "open"
    return None if known else True


def describe(names: list[str], rows: list[list]) -> dict:
    columns = []
    for position, name in enumerate(names):
        cells = list(_cells(rows, position))
        if not cells or not name:
            continue
        day_first = _day_first(cells)
        enough = max(1, MOSTLY * len(cells))
        kind = "text"
        if sum(day_of(cell, day_first is not False) is not None for cell in cells) >= enough:
            kind = "date"
        elif sum(number_of(cell) is not None for cell in cells) >= enough:
            kind = "number"
        columns.append(
            {
                "position": position,
                "name": name,
                "kind": kind,
                "examples": [_text(cell)[:100] for cell in cells[:EXAMPLES]],
                "day_first": day_first if kind == "date" else None,
            }
        )
    return {"columns": columns, "rows": len(rows)}


def add_up(rows: list[list], today: date, choices: dict) -> dict:
    """{"points": [[day, group, column, sum, how many cells], ...]}"""
    points: dict[tuple, list] = {}
    without_day = in_future = unreadable = 0
    for row in rows:
        row += [None] * (MAX_COLUMNS - len(row))
        day = day_of(row[choices["date"]], choices["day_first"])
        if day is None:
            without_day += 1
            continue
        if day > today:  # a plan or a mistake, but not something that happened
            in_future += 1
            continue
        group = None
        if choices["group"] is not None:
            group = _text(row[choices["group"]])[:200] or None
        for column in choices["numbers"]:
            number = number_of(row[column])
            if number is None:
                unreadable += bool(_cell(row[column]))
                continue
            point = points.setdefault((day, group, column), [Decimal(0), 0])
            point[0] += number
            point[1] += 1
    if len(points) > MAX_POINTS:
        raise UnreadableFile(
            "This table has too many different days and groups. Split it up, or"
            " choose no group."
        )
    if not points:
        raise UnreadableFile(
            "No numbers with a day were found. Check which columns you chose."
        )
    return {
        "points": [
            [day.isoformat(), group, column, f"{total:f}", count]
            for (day, group, column), (total, count) in points.items()
        ],
        "without_day": without_day,
        "in_future": in_future,
        "unreadable": unreadable,
    }


def main() -> None:
    logging.disable()
    path, kind, today, *choices = sys.argv[1:]
    try:
        names, rows = read(path, kind)
        answer = (
            add_up(rows, date.fromisoformat(today), json.loads(choices[0]))
            if choices
            else describe(names, rows)
        )
    except UnreadableFile as error:
        answer = {"error": str(error)}
    except Exception as error:  # damaged files fail in many different ways
        print(type(error).__name__, file=sys.stderr)
        answer = {"error": "This table could not be read. It may be damaged."}
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
