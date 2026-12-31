from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import database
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


def test_other_websites_cannot_read_answers_in_a_browser():
    # Our own page uses the same address as the API, so it needs no permission.
    response = client.get("/health", headers={"Origin": "http://other-site.example"})
    assert "access-control-allow-origin" not in response.headers
