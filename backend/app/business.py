"""The company's own numbers: bring in a table, see weeks, months and quarters side by
side, ask the AI for a report, and download it.

A table comes twice: for the preview, and again with what the person chose. The file
itself is never kept, only its numbers. business_flow.py writes the reports.
"""

import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import delete, func, select

from app import audit, business_files, business_numbers, planning, storage, uploads
from app.auth import Account, Db
from app.config import settings
from app.models import (
    BusinessImport,
    BusinessMetric,
    BusinessPoint,
    BusinessReport,
    Company,
    DocumentKind,
    ResearchPeriod,
    ResearchStatus,
    User,
)
from app.permissions import Permission, require
from app.profile import missing_info
from app.schemas import (
    BusinessNumbers,
    BusinessReportDetails,
    BusinessReportInfo,
    BusinessReportRequest,
    ImportChoices,
    ImportInfo,
    ImportResult,
    MetricChoice,
    TablePreview,
)
from app.tenancy import CompanySession

router = APIRouter(prefix="/business", tags=["business"])
Viewer = Annotated[Account, Depends(require(Permission.VIEW_INTELLIGENCE))]
Editor = Annotated[Account, Depends(require(Permission.RUN_RESEARCH))]
FileName = Annotated[str, Query(max_length=1000)]

MAX_BYTES = 5 * 1024 * 1024
MAX_METRICS = 20
MAX_COMPANY_POINTS = 100_000
SECONDS_TO_READ = 60
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _kind_of(name: str) -> DocumentKind:
    ending = Path(name).suffix[1:].lower()
    if ending not in (DocumentKind.CSV, DocumentKind.XLSX):
        raise uploads.refuse("Numbers can come from a CSV or XLSX file.")
    return DocumentKind(ending)


def _read_table(path: Path, kind: DocumentKind, today: date, *choices: str) -> dict:
    """Runs tables.py."""
    try:
        result = subprocess.run(
            [
                *(sys.executable, "-W", "ignore", "-m", "app.tables"),
                *(str(path), kind.value, today.isoformat(), *choices),
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            timeout=SECONDS_TO_READ,
        )
        answer = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise uploads.refuse("Reading this table took too long. Split it up.") from None
    except ValueError:  # it ended without an answer
        raise uploads.refuse("This table could not be read.") from None
    if error := answer.get("error"):
        raise uploads.refuse(error)
    return answer


async def _receive(
    request: Request,
    company_id: int,
    kind: DocumentKind,
    today: date,
    use: Callable[[dict], None],
    *choices: str,
) -> None:
    answer: dict[str, Any] = {}

    def check(path: Path) -> None:
        storage.check_content(path, kind)
        answer.update(_read_table(path, kind, today, *choices))
        path.unlink()  # before anything is saved, so that it is never kept

    await uploads.receive(
        request, company_id, MAX_BYTES, check, lambda key, size: use(answer)
    )


@router.post("/preview", response_model=TablePreview)
async def preview(name: FileName, account: Editor, request: Request, db: Db):
    """What is in this table. Nothing is saved."""
    found: dict[str, Any] = {}
    await _receive(
        request,
        account.company.id,
        _kind_of(uploads.clean_name(name)),
        planning.company_today(db),
        found.update,
    )
    return found


@router.post(
    "/imports", status_code=status.HTTP_201_CREATED, response_model=ImportResult
)
async def add_numbers(
    name: FileName,
    choices: Annotated[str, Query(max_length=10_000)],
    account: Editor,
    request: Request,
    db: Db,
):
    """The same file again, with ImportChoices as JSON. For a number that is already
    there, the new table replaces everything between its first and last day."""
    try:
        wanted = ImportChoices.model_validate_json(choices)
    except ValidationError as error:
        raise RequestValidationError(
            [item | {"loc": ("query", *(item["loc"] or ("choices",)))} for item in error.errors()]
        ) from None
    name = uploads.clean_name(name)
    saved: dict[str, Any] = {}
    for_reader = {
        "date": wanted.date,
        "day_first": wanted.day_first,
        "group": wanted.group,
        "numbers": [metric.column for metric in wanted.metrics],
    }
    await _receive(
        request,
        account.company.id,
        _kind_of(name),
        planning.company_today(db),
        lambda answer: saved.update(
            _save(db, name, wanted.metrics, answer, account, request)
        ),
        json.dumps(for_reader),
    )
    return saved


def _lock_company(db: CompanySession, account: Account) -> None:
    """The commit makes the next queries see what others saved before the lock."""
    db.commit()
    db.execute(
        select(Company.id).where(Company.id == account.company.id).with_for_update()
    )


def _metric(db: CompanySession, choice: MetricChoice) -> BusinessMetric:
    """MySQL decides whether the name is already there, so that sales is Sales."""
    metric = db.scalar(select(BusinessMetric).where(BusinessMetric.name == choice.name))
    if metric is None:
        if db.scalar(select(func.count(BusinessMetric.id))) >= MAX_METRICS:
            raise _conflict(
                f"You already have {MAX_METRICS} numbers. Remove a table first."
            )
        metric = BusinessMetric(name=choice.name)
        db.add(metric)
    metric.how, metric.better = choice.how, choice.better
    db.flush()
    return metric


def _save(
    db: CompanySession,
    file_name: str,
    choices: list[MetricChoice],
    answer: dict,
    account: Account,
    request: Request,
) -> dict[str, Any]:
    _lock_company(db, account)
    metrics = {choice.column: _metric(db, choice) for choice in choices}
    if len({metric.id for metric in metrics.values()}) < len(metrics):
        raise uploads.refuse("Give every number its own name.")
    points = [
        (date.fromisoformat(day), group, metrics[column].id, Decimal(total), cells)
        for day, group, column, total, cells in answer["points"]
    ]
    if empty := set(metrics) - {point[2] for point in answer["points"]}:
        names = ", ".join(metrics[column].name for column in sorted(empty))
        raise uploads.refuse(f"No numbers were found for: {names}.")
    row = BusinessImport(
        file_name=file_name,
        first_day=min(point[0] for point in points),
        last_day=max(point[0] for point in points),
        uploaded_by_id=account.user.id,
    )
    db.add(row)
    db.flush()
    for metric in metrics.values():
        days = [point[0] for point in points if point[2] == metric.id]
        db.execute(
            delete(BusinessPoint)
            .where(
                BusinessPoint.metric_id == metric.id,
                BusinessPoint.day.between(min(days), max(days)),
            )
            .execution_options(synchronize_session=False)
        )
    used = db.scalar(select(func.count(BusinessPoint.id)))
    if used + len(points) > MAX_COMPANY_POINTS:
        raise _conflict("There are too many numbers. Remove an older table first.")
    # Much faster than one by one. It goes around the checks of tenancy.py, so the
    # company is filled in here.
    db.bulk_insert_mappings(
        BusinessPoint,
        [
            {
                "company_id": account.company.id,
                "import_id": row.id,
                "metric_id": metric_id,
                "day": day,
                "group_name": group,
                "total": total,
                "cells": cells,
            }
            for day, group, metric_id, total, cells in points
        ],
    )
    audit.record(
        db,
        "business_numbers_added",
        request,
        user_id=account.user.id,
        details={"name": file_name},
    )
    db.commit()
    names = sorted(metric.name for metric in metrics.values())
    return _import_info(row, account.user, names).model_dump() | {
        "notes": _left_out(answer)
    }


def _left_out(answer: dict) -> list[str]:
    texts = (
        ("without_day", "rows without a readable date, such as a total at the end"),
        ("in_future", "rows with a day in the future"),
        ("unreadable", "cells that are not a number"),
    )
    return [f"{answer[key]:,} {text}" for key, text in texts if answer[key]]


def _import_info(row: BusinessImport, user: User, names: list[str]) -> ImportInfo:
    return ImportInfo(
        id=row.id,
        file_name=row.file_name,
        first_day=row.first_day,
        last_day=row.last_day,
        metrics=names,
        uploaded_by=user.full_name,
        created_at=row.created_at,
    )


@router.get("/imports", response_model=list[ImportInfo])
def list_imports(account: Viewer, db: Db):
    """Newest first."""
    names: dict[int, list[str]] = {}
    for import_id, name in db.execute(
        select(BusinessPoint.import_id, BusinessMetric.name)
        .join(BusinessMetric, BusinessMetric.id == BusinessPoint.metric_id)
        .distinct()
        .order_by(BusinessMetric.name)
    ):
        names.setdefault(import_id, []).append(name)
    rows = db.execute(
        select(BusinessImport, User)
        .join(User, User.id == BusinessImport.uploaded_by_id)
        .order_by(BusinessImport.id.desc())
    )
    return [_import_info(row, user, names.get(row.id, [])) for row, user in rows]


@router.delete("/imports/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_import(import_id: int, account: Editor, request: Request, db: Db) -> None:
    """Removes its numbers for good. Older ones that it replaced do not come back."""
    _lock_company(db, account)
    row = db.get(BusinessImport, import_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Table not found.")
    db.delete(row)  # MySQL removes its points
    audit.record(
        db,
        "business_numbers_removed",
        request,
        user_id=account.user.id,
        details={"name": row.file_name},
    )
    db.flush()
    # A number without anything left does not count for the limit.
    still_used = set(db.scalars(select(BusinessPoint.metric_id).distinct()))
    for metric in db.scalars(select(BusinessMetric)).all():
        if metric.id not in still_used:
            db.delete(metric)
    db.commit()


@router.get("", response_model=BusinessNumbers)
def get_numbers(account: Viewer, db: Db, period: ResearchPeriod = ResearchPeriod.MONTH):
    return {
        "period": period,
        "metrics": business_numbers.numbers(db, period, planning.company_today(db)),
        "is_free_ai": settings.ai_mode == "gemini",
    }


def _download(data: bytes, media_type: str, name: str) -> Response:
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/file", response_class=Response)
def download_numbers(
    account: Viewer, db: Db, period: ResearchPeriod = ResearchPeriod.MONTH
) -> Response:
    """As an Excel file."""
    today = planning.company_today(db)
    metrics = business_numbers.numbers(db, period, today)
    if not metrics:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There are no numbers yet.")
    data = business_files.numbers_file(period, metrics)
    return _download(data, EXCEL, f"numbers-{period}-{today}.xlsx")


def _report_info(report: BusinessReport, user: User) -> dict[str, Any]:
    values = {name: getattr(report, name) for name in BusinessReportInfo.COLUMNS}
    return values | {"requested_by": user.full_name}


@router.post(
    "/reports", status_code=status.HTTP_202_ACCEPTED, response_model=BusinessReportInfo
)
def start_report(
    data: BusinessReportRequest, account: Editor, request: Request, db: Db
):
    """Asks the worker. One report at a time; asking again returns the busy one."""
    _lock_company(db, account)
    busy = db.scalar(
        select(BusinessReport).where(
            BusinessReport.status.in_([ResearchStatus.WAITING, ResearchStatus.RUNNING])
        )
    )
    if busy is not None:
        if busy.period is not data.period:
            raise _conflict(
                f"The report about the {busy.period} is not finished yet. Please wait"
                " for it."
            )
        return _report_info(busy, db.get(User, busy.requested_by_id))
    if missing := missing_info(db).required:
        names = ", ".join(name.replace("_", " ") for name in missing)
        raise _conflict(
            f"Complete the business profile first. Still missing: {names}."
        )
    report = BusinessReport(period=data.period, requested_by_id=account.user.id)
    db.add(report)
    audit.record(
        db,
        "business_report_requested",
        request,
        user_id=account.user.id,
        details={"period": data.period},
    )
    db.commit()
    return _report_info(report, account.user)


@router.get("/reports", response_model=list[BusinessReportInfo])
def list_reports(
    account: Viewer,
    db: Db,
    before_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Newest first."""
    query = (
        select(BusinessReport, User)
        .join(User, User.id == BusinessReport.requested_by_id)
        .order_by(BusinessReport.id.desc())
        .limit(limit)
    )
    if before_id is not None:
        query = query.where(BusinessReport.id < before_id)
    return [_report_info(report, user) for report, user in db.execute(query)]


def _report(db: CompanySession, report_id: int) -> BusinessReportDetails:
    report = db.get(BusinessReport, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return BusinessReportDetails(
        **_report_info(report, db.get(User, report.requested_by_id)),
        summary=report.summary,
        insights=report.insights,
        numbers=report.numbers,
        gaps=report.gaps,
    )


@router.get("/reports/{report_id}", response_model=BusinessReportDetails)
def get_report(report_id: int, account: Viewer, db: Db):
    return _report(db, report_id)


@router.get("/reports/{report_id}/file", response_class=Response)
def download_report(report_id: int, account: Viewer, db: Db) -> Response:
    """As a Word file."""
    report = _report(db, report_id)
    if report.status is not ResearchStatus.READY:
        raise _conflict("This report is not ready.")
    data = business_files.report_file(account.company.name, report.model_dump())
    day = f"{report.finished_at:%Y-%m-%d}"
    return _download(data, WORD, f"business-report-{report.period}-{day}.docx")
