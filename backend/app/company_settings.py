"""The company's own settings: its name and time zone."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app import audit, social
from app.auth import Account, Db
from app.config import settings
from app.permissions import Permission, require
from app.schemas import (
    TIME_ZONES,
    CompanySettings,
    CompanySettingsUpdate,
    Connections,
)

router = APIRouter(prefix="/company", tags=["company settings"])
Member = Annotated[Account, Depends(require(Permission.VIEW_COMPANY))]
Admin = Annotated[Account, Depends(require(Permission.MANAGE_COMPANY))]


@router.get("", response_model=CompanySettings)
def get_settings(account: Member):
    return account.company


@router.get("/time-zones", response_model=list[str])
def list_time_zones(account: Member):
    return TIME_ZONES


@router.get("/connections", response_model=Connections)
def list_connections(account: Admin):
    return Connections(
        ai_is_mock=settings.ai_mode == "mock",
        ai_model=settings.gemini_model if settings.ai_mode == "gemini" else None,
        search_is_connected=settings.ai_mode != "mock"
        and bool(settings.tavily_api_key.get_secret_value()),
        social_is_mock=settings.social_mode_default == "mock",
        real_platforms=social.real_platforms(),
        search_model=settings.embedding_model,
    )


@router.put("", response_model=CompanySettings)
def save_settings(data: CompanySettingsUpdate, account: Admin, request: Request, db: Db):
    company = account.company
    changed = [name for name, value in data if getattr(company, name) != value]
    if changed:
        for name in changed:
            setattr(company, name, getattr(data, name))
        audit.record(
            db,
            "company_settings_changed",
            request,
            user_id=account.user.id,
            details={"fields": changed},
        )
        db.commit()
    return company
