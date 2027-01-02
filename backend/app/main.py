"""FastAPI application."""

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app import (
    accounts,
    analytics,
    audit_api,
    auth,
    business,
    companies,
    company_settings,
    competitors,
    contents_api,
    dashboard,
    database,
    documents,
    ideas,
    invitations,
    knowledge,
    media,
    meta_api,
    pages,
    passwords,
    posts_api,
    profile,
    quick_posts,
    research,
    strategies_api,
    team,
    topics_api,
)
from app.config import settings

# The page that lists every API is only for development.
IS_LIVE = settings.app_env != "development"
app = FastAPI(title="MarketMind API", openapi_url=None if IS_LIVE else "/openapi.json")
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",  # answers contain private data
}


@app.middleware("http")
async def add_safe_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SAFE_HEADERS.items():
        response.headers.setdefault(name, value)
    if settings.demo:
        response.headers["X-Robots-Tag"] = "noindex"  # not for search engines
    return response


def refuse_other_websites(request: Request) -> None:
    """Browsers say which website sent a change. Only our own page may."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin not in (
        None,
        settings.frontend_url,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Request not allowed.")


@app.exception_handler(RequestValidationError)
def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
    # The default answer repeats what was typed, which could be a password.
    problems = [
        {"field": str(item["loc"][-1]), "message": item["msg"].removeprefix("Value error, ")}
        for item in error.errors()
    ]
    return JSONResponse({"detail": problems}, status.HTTP_422_UNPROCESSABLE_CONTENT)


@app.exception_handler(StaleDataError)
def changed_at_the_same_moment(request: Request, error: StaleDataError) -> JSONResponse:
    """Two people saved the same thing at once: see Versioned in models.py."""
    conflict = profile.CHANGED_BY_SOMEONE_ELSE
    return JSONResponse({"detail": conflict.detail}, conflict.status_code)


api = APIRouter(prefix="/api", dependencies=[Depends(refuse_other_websites)])
for module in (
    auth,
    passwords,
    invitations,
    team,
    audit_api,
    companies,
    company_settings,
    profile,
    documents,
    knowledge,
    competitors,
    research,
    business,
    strategies_api,
    ideas,
    topics_api,
    contents_api,
    media,
    meta_api,
    accounts,
    posts_api,
    quick_posts,
    analytics,
    dashboard,
):
    api.include_router(module.router)
app.include_router(api)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    connected = database.database_is_connected()
    if not connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "backend": "connected",
        "database": "connected" if connected else "unavailable",
    }


if settings.serve_pages:  # last, because it answers every other address
    app.include_router(pages.router)
