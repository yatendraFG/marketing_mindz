"""Reads settings from the .env file in the project root."""

from pathlib import Path

from pydantic import SecretStr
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

    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str
    db_user: str
    db_password: SecretStr  # SecretStr keeps the password out of logs


settings = Settings()
