"""The free demo on the internet: see docs/RENDER_DEMO.md."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

from app import embeddings, pages, tidb
from app.config import Settings, settings
from app.models import User

DIALECT = mysql.dialect()
DATABASE = {"db_name": "x", "db_user": "x", "db_password": "x"}


def test_a_demo_is_never_real(monkeypatch):
    monkeypatch.setenv("DEMO", "true")
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.setenv("SOCIAL_MODE_DEFAULT", "buffer")
    monkeypatch.setenv("BUFFER_COMPANY_ID", "1")
    for key in (
        "GEMINI_API_KEY",
        "TAVILY_API_KEY",
        "BUFFER_API_KEY",
        "BUFFER_CLIENT_ID",
        "BUFFER_CLIENT_SECRET",
        "META_APP_ID",
        "META_APP_SECRET",
    ):
        monkeypatch.setenv(key, "secret")

    demo = Settings(_env_file=None, **DATABASE)

    assert (demo.ai_mode, demo.social_mode_default) == ("mock", "mock")
    assert demo.buffer_company_id is None
    assert demo.buffer_client_id == demo.buffer_client_secret.get_secret_value() == ""
    assert demo.meta_app_id == demo.meta_app_secret.get_secret_value() == ""
    for key in (demo.gemini_api_key, demo.tavily_api_key, demo.buffer_api_key):
        assert key.get_secret_value() == ""


def test_render_gives_the_address(monkeypatch):
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://demo.example")
    assert Settings(_env_file=None, **DATABASE).frontend_url == "https://demo.example"


def test_tidb_gets_sql_that_it_knows():
    table = tidb.translate(str(CreateTable(User.__table__).compile(dialect=DIALECT)))
    assert "utf8mb4_0900_as_ci" not in table
    assert "utf8mb4_bin" in table
    assert table.endswith(") AUTO_ID_CACHE 1")

    query = select(User.id).with_for_update(read=True).compile(dialect=DIALECT)
    assert tidb.translate(str(query)).endswith("FOR UPDATE")
    # Everything else stays as it is.
    assert tidb.translate("SELECT 1") == "SELECT 1"


def test_the_demo_does_not_keep_the_search_model(monkeypatch):
    monkeypatch.setattr(settings, "demo", True)
    asked = []
    monkeypatch.setattr(
        embeddings,
        "embed_in_separate_program",
        lambda texts: asked.extend(texts) or [b"vector"],
    )
    assert embeddings.embed_question("bread") == b"vector"
    assert asked == [embeddings.QUESTION + "bread"]


@pytest.fixture
def site(tmp_path, monkeypatch):
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("the app")
    (folder / "assets" / "app-1.js").write_text("code")
    (tmp_path / "secret.txt").write_text("secret")
    monkeypatch.setattr(pages, "FOLDER", folder)
    app = FastAPI()
    app.include_router(pages.router)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", "/create", "/content/5", "/%2e%2e/secret.txt"])
def test_pages(site, path):
    response = site.get(path)
    assert response.status_code == 200
    assert response.text == "the app"  # never a file outside of the folder
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-cache"


def test_files_of_the_pages(site):
    response = site.get("/assets/app-1.js")
    assert response.text == "code"
    assert "immutable" in response.headers["cache-control"]


@pytest.mark.parametrize("path", ["/api/unknown", "/api", "/assets/old.js"])
def test_unknown_addresses_are_not_a_page(site, path):
    assert site.get(path).status_code == 404


def test_a_missing_setting_does_not_show_the_others(monkeypatch):
    monkeypatch.delenv("DB_NAME", raising=False)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, db_user="x", db_password="very-secret")
    assert "db_name" in str(error.value)
    assert "secret" not in str(error.value)
