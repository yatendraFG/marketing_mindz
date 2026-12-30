"""FastAPI application."""

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app import database
from app.config import settings

app = FastAPI(title="MarketMind API")

# Lets the React page, which runs on another port, call this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_methods=["GET"],
)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    connected = database.database_is_connected()
    if not connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "backend": "connected",
        "database": "connected" if connected else "unavailable",
    }
