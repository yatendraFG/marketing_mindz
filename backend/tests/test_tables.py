"""Reading business numbers out of CSV and Excel files, without the database."""

import io
import json
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from app import tables
from app.extraction import UnreadableFile

TODAY = date(2026, 12, 15)
BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("12", "12"),
        ("-3.5", "-3.5"),
        ("1,234.50", "1234.50"),
        ("1.234,50", "1234.50"),
        ("1,00,000", "100000"),
        ("₹ 2,500/-", "2500"),
        ("Rs. 99", "99"),
        ("$1,000", "1000"),
        ("(500)", "-500"),
        ("12%", "12"),
        ("1,5", "1.5"),
        ("0,125", "0.125"),
        (7, "7"),
        (2.5, "2.5"),
        ("", None),
        (None, None),
        (True, None),
        ("n/a", None),
        ("-", None),
        ("nan", None),
        (float("nan"), None),
        ("1e400", None),
        ("12 kg", None),
        ("9" * 20, None),
    ],
)
def test_numbers(text, number):
    assert tables.number_of(text) == (None if number is None else Decimal(number))


@pytest.mark.parametrize(
    ("text", "day_first", "day"),
    [
        ("2026-03-04", True, date(2026, 3, 4)),
        ("2026-03-04 10:30:00", True, date(2026, 3, 4)),
        ("2026-03", True, date(2026, 3, 1)),
        ("03/04/2026", True, date(2026, 4, 3)),
        ("03/04/2026", False, date(2026, 3, 4)),
        ("3.4.26", True, date(2026, 4, 3)),
        ("31/12/2026", False, None),
        ("5 March 2026", True, date(2026, 3, 5)),
        ("Mar-26", True, date(2026, 3, 1)),
        ("March 5, 2026", True, date(2026, 3, 5)),
        (datetime(2026, 3, 4, 9), True, date(2026, 3, 4)),
        ("2026-02-30", True, None),
        ("1999-01-01", True, None),
        ("Total", True, None),
        ("12", True, None),
        ("", True, None),
    ],
)
def test_days(text, day_first, day):
    assert tables.day_of(text, day_first) == day


@pytest.fixture
def table(tmp_path):
    def write(text, encoding="utf-8"):
        path = tmp_path / "table"
        path.write_bytes(text.encode(encoding))
        return tables.read(str(path), "csv")

    return write


def columns(found):
    return [(c["name"], c["kind"], c["day_first"]) for c in found["columns"]]


def test_what_is_in_a_table(table):
    names, rows = table(
        "Sales of my shop\n\n"
        "Date;Product;Sales;Remark\n"
        "01/12/2026;Bread;1.200,50;\n"
        "02/12/2026;Cake;300;late\n"
    )
    found = tables.describe(names, rows)
    assert found["rows"] == 2
    assert columns(found) == [
        ("Date", "date", None),  # 1 December or 12 January: a person must say it
        ("Product", "text", None),
        ("Sales", "number", None),
        ("Remark", "text", None),
    ]
    assert found["columns"][2]["examples"] == ["1.200,50", "300"]


@pytest.mark.parametrize(
    ("days", "day_first"),
    [
        (("01/12/2026", "13/12/2026"), True),
        (("01/12/2026", "12/13/2026"), False),
        (("2026-12-01", "2026-12-02"), True),
    ],
)
def test_the_order_of_day_and_month(table, days, day_first):
    found = tables.describe(*table("Date,Sales\n" + "".join(f"{d},1\n" for d in days)))
    assert columns(found)[0] == ("Date", "date", day_first)


CHOICES = {"date": 0, "day_first": True, "group": 1, "numbers": [2]}


def test_rows_of_a_day_are_added_up(table):
    _, rows = table(
        "Date,Product,Sales\n"
        "2026-12-01,Bread,10\n"
        "2026-12-01,Bread,5.5\n"
        "2026-12-01,Cake,\n"  # nothing, which is not 0
        "2026-12-02,Cake,unknown\n"
        "2026-12-02,,0\n"
        "2026-12-31,Bread,99\n"  # has not happened yet
        "Total,,15.5\n"
    )
    assert tables.add_up(rows, TODAY, CHOICES) == {
        "points": [
            ["2026-12-01", "Bread", 2, "15.5", 2],
            ["2026-12-02", None, 2, "0", 1],
        ],
        "without_day": 1,
        "in_future": 1,
        "unreadable": 1,
    }


def test_tables_that_cannot_be_used(table, monkeypatch):
    with pytest.raises(UnreadableFile, match="No table was found"):
        table("Date,Sales\n")
    with pytest.raises(UnreadableFile, match="No table was found"):
        table("only\none\ncolumn\n")
    _, rows = table("Date,Product,Sales\nTotal,x,5\n")
    with pytest.raises(UnreadableFile, match="No numbers with a day"):
        tables.add_up(rows, TODAY, CHOICES)
    monkeypatch.setattr(tables, "MAX_ROWS", 1)
    with pytest.raises(UnreadableFile, match="more than 1 rows"):
        table("Date,Sales\n2026-12-01,1\n2026-12-02,1\n")


def program(path, kind, *choices):
    result = subprocess.run(
        [sys.executable, "-m", "app.tables", str(path), kind, str(TODAY), *choices],
        cwd=BACKEND,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_the_program_reads_excel(tmp_path):
    book = Workbook()
    sheet = book.create_sheet("Data")  # the first sheet stays empty
    sheet.append(["Month", "Shop", "Orders"])
    sheet.append([datetime(2026, 10, 1), "A  B", 12])
    sheet.append([datetime(2026, 11, 1), "A", 2.5])
    data = io.BytesIO()
    book.save(data)
    path = tmp_path / "file-without-ending"
    path.write_bytes(data.getvalue())
    found = program(path, "xlsx")
    assert [c["kind"] for c in found["columns"]] == ["date", "text", "number"]
    points = program(path, "xlsx", json.dumps(CHOICES))["points"]
    assert [point[3] for point in points] == ["12", "2.5"]
    path.write_bytes(b"PK\x03\x04 broken")
    assert program(path, "xlsx") == {
        "error": "This table could not be read. It may be damaged."
    }
