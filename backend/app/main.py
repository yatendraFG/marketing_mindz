"""FastAPI application."""

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import (
    audit_api,
    auth,
    companies,
    database,
    invitations,
    passwords,
    team,
)
from app.config import settings

app = FastAPI(title="MarketMind API")

# Lets the React page, which runs on another port, call this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_methods=["GET"],
)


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
        {"field": str(item["loc"][-1]), "message": item["msg"]}
        for item in error.errors()
    ]
    return JSONResponse({"detail": problems}, status.HTTP_422_UNPROCESSABLE_CONTENT)


api = APIRouter(prefix="/api", dependencies=[Depends(refuse_other_websites)])
for module in (auth, passwords, invitations, team, audit_api, companies):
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
