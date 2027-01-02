"""Reads settings from the .env file in the project root."""

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # .env also holds settings for later stages, so unknown names are ignored.
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # a server writes errors into its log
    )

    app_env: str = "development"
    # Render says itself under which address the app can be reached.
    frontend_url: str = Field(
        "http://localhost:5173",
        validation_alias=AliasChoices("frontend_url", "render_external_url"),
    )
    serve_pages: bool = False  # see pages.py

    # A public demo where anyone can register: never with a real AI or real accounts,
    # and with little memory. See docs/RENDER_DEMO.md.
    demo: bool = False

    # Uploaded documents. Private, and never saved in Git.
    storage_dir: Path = PROJECT_ROOT / "storage"

    # Search model. After changing it, every document must be read again.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    model_dir: Path = PROJECT_ROOT / "models"

    # "mock" is free and gives sample answers. See ai.py.
    ai_mode: Literal["mock", "gemini", "anthropic"] = "mock"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.8-flash"
    tavily_api_key: SecretStr = SecretStr("")  # internet search: see web_search.py

    # "mock" posts nothing anywhere. See social.py.
    social_mode_default: Literal["mock", "buffer", "real"] = "mock"
    buffer_api_key: SecretStr = SecretStr("")
    # The one company that may use the Buffer account of this key: see buffer.py.
    buffer_company_id: int | None = None
    # The sign-in at Buffer for all other companies: see buffer_login.py.
    buffer_client_id: str = ""
    buffer_client_secret: SecretStr = SecretStr("")
    buffer_redirect_url: str = ""  # empty: on the address of the pages
    # Our own app at Meta, for Facebook Pages of every company: see meta_login.py.
    meta_app_id: str = ""
    meta_app_secret: SecretStr = SecretStr("")
    meta_config_id: str = ""  # only for an app with "Facebook Login for Business"
    meta_redirect_url: str = ""  # empty: on the address of the pages
    meta_app_is_live: bool = False  # before, only testers can use it and see its posts
    token_encryption_key: SecretStr = SecretStr("")

    # Emails with a password link, also in the demo. See mailer.py.
    brevo_api_key: SecretStr = SecretStr("")
    mail_from: str = ""  # a sender that was confirmed at Brevo

    db_kind: Literal["mysql", "tidb"] = "mysql"  # see tidb.py
    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str
    db_user: str
    db_password: SecretStr  # SecretStr keeps the password out of logs

    @field_validator("buffer_company_id", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def _demo_is_never_real(self) -> "Settings":
        if self.demo:
            self.ai_mode = self.social_mode_default = "mock"
            self.gemini_api_key = self.tavily_api_key = SecretStr("")
            self.buffer_api_key, self.buffer_company_id = SecretStr(""), None
            self.buffer_client_id, self.buffer_client_secret = "", SecretStr("")
            self.meta_app_id, self.meta_app_secret = "", SecretStr("")
        return self


settings = Settings()
