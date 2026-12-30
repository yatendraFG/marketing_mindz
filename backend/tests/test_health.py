from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import database
from app.config import settings
from app.main import app

client = TestClient(app)


def test_health_with_real_mysql():
    """Needs the local MySQL service to be running."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"backend": "connected", "database": "connected"}


def test_health_when_mysql_is_down(monkeypatch):
    # Nothing listens on port 1, so this acts like a stopped MySQL server.
    broken = create_engine(
        "mysql+pymysql://someone:hidden-password@127.0.0.1:1/nothing",
        connect_args={"connect_timeout": 2},
    )
    monkeypatch.setattr(database, "engine", broken)

    response = client.get("/health")

    assert response.status_code == 503
    # An exact match also proves that no error details are exposed.
    assert response.json() == {"backend": "connected", "database": "unavailable"}


def test_only_the_frontend_may_call_the_api_from_a_browser():
    allowed = client.get("/health", headers={"Origin": settings.frontend_url})
    blocked = client.get("/health", headers={"Origin": "http://other-site.example"})

    assert allowed.headers["access-control-allow-origin"] == settings.frontend_url
    assert "access-control-allow-origin" not in blocked.headers
