"""All settings, read from the environment.

A setting that belongs to an optional feature is checked only when that feature
is switched on. Error messages name the setting and never show its value.
"""

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class ConfigError(SystemExit):
    """Bad settings. Stops the process with the message and no stack trace."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )

    app_env: Literal["development", "staging", "production"] = "development"
    # Needed settings default to empty so one message can name all that are missing.
    app_base_url: str = ""
    database_url: SecretStr = SecretStr("")
    db_pool_size: int = Field(default=10, ge=1)
    link_secret: SecretStr = SecretStr("")

    # M7: email and jobs
    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_tls: str = "none"
    email_from: str = ""
    email_daily_limit: int = 90
    email_only_to: str = ""
    jobs_mode: Literal["loop", "http"] = "loop"

    # M9: photos
    storage_backend: Literal["local", "gcs"] = "local"
    photo_dir: str = "/data/photos"
    gcs_bucket: str = ""

    # M11: chat
    llm_provider: Literal["mock", "openrouter"] = "mock"
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_model: str = "openrouter/free"
    google_ai_api_key: SecretStr = SecretStr("")
    google_ai_model: str = ""
    llm_data_collection: str = "deny"
    llm_daily_limit: int = 45

    # M13: map
    google_maps_embed_key: str = ""

    @model_validator(mode="after")
    def check_needed_settings(self) -> Self:
        problems: list[str] = []

        if not self.app_base_url:
            problems.append("APP_BASE_URL is empty")
        elif not _is_web_address(self.app_base_url):
            problems.append("APP_BASE_URL must start with http:// or https:// and a host name")

        if _is_blank(self.database_url):
            problems.append("DATABASE_URL is empty")
        else:
            problems.extend(_database_url_problems(self.database_url))

        if _is_blank(self.link_secret):
            problems.append("LINK_SECRET is empty")
        if self.llm_provider == "openrouter" and _is_blank(self.openrouter_api_key):
            problems.append("OPENROUTER_API_KEY is empty, but LLM_PROVIDER is openrouter")
        if self.storage_backend == "gcs" and not self.gcs_bucket:
            problems.append("GCS_BUCKET is empty, but STORAGE_BACKEND is gcs")

        # M9 adds here: a deployed app also refuses STORAGE_BACKEND=local.
        if self.app_env != "development" and self.app_base_url.lower().startswith("http://"):
            problems.append(f"APP_BASE_URL must start with https:// when APP_ENV is {self.app_env}")

        if problems:
            raise ValueError("\n".join(problems))
        return self


def _is_blank(secret: SecretStr) -> bool:
    return not secret.get_secret_value().strip()


def _is_web_address(value: str) -> bool:
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def _database_url_problems(database_url: SecretStr) -> list[str]:
    try:
        url = make_url(database_url.get_secret_value())
    except ArgumentError, ValueError:
        return ["DATABASE_URL is not a valid database address"]
    if url.drivername != "postgresql+asyncpg":
        return ["DATABASE_URL must start with postgresql+asyncpg://"]
    if not url.password:
        return ["DATABASE_URL has no password. Fill in POSTGRES_PASSWORD"]
    return []


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        lines: list[str] = []
        for item in error.errors(include_input=False, include_url=False):
            message = item["msg"].removeprefix("Value error, ")
            name = ".".join(str(part) for part in item["loc"]).upper()
            lines.extend([f"{name}: {message}"] if name else message.splitlines())
    text = "\n".join(f"  - {line}" for line in lines)
    raise ConfigError(f"Datiemo cannot start. Fix these settings:\n{text}")


@lru_cache
def get_settings() -> Settings:
    """The settings for this process, read once."""
    return load_settings()
