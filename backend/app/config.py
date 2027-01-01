"""Reads settings from the .env file in the project root."""

from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # .env also holds settings for later stages, so unknown names are ignored.
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    frontend_url: str = "http://localhost:5173"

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

    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str
    db_user: str
    db_password: SecretStr  # SecretStr keeps the password out of logs

    @field_validator("buffer_company_id", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value


settings = Settings()
