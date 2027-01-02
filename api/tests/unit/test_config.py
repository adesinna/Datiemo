"""T03: the app will not start with an empty secret."""

import subprocess
import sys

import pytest

from app.config import ConfigError, Settings, load_settings
from tests.support import API_DIR, APP_ENV, server_env


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start from known values, whatever this machine's own settings are."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in APP_ENV.items():
        monkeypatch.setenv(name, value)


def test_valid_settings_load() -> None:
    settings = load_settings()
    assert settings.app_base_url == "http://app.example.test"
    assert settings.link_secret.get_secret_value() == "link-secret-value"
    assert settings.db_pool_size == 10


@pytest.mark.parametrize("name", ["APP_BASE_URL", "DATABASE_URL", "LINK_SECRET"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_needed_setting_is_empty(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=f"{name} is empty"):
        load_settings()


def test_every_empty_setting_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINK_SECRET", "")
    monkeypatch.setenv("APP_BASE_URL", "")
    with pytest.raises(ConfigError) as error:
        load_settings()
    assert "LINK_SECRET" in str(error.value)
    assert "APP_BASE_URL" in str(error.value)


def test_empty_database_password(monkeypatch: pytest.MonkeyPatch) -> None:
    # What compose.yaml builds when POSTGRES_PASSWORD is empty.
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:@db:5432/datiemo")
    with pytest.raises(ConfigError, match="POSTGRES_PASSWORD"):
        load_settings()


def test_empty_optional_settings_are_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SMTP_USER", "SMTP_PASSWORD", "GCS_BUCKET", "GOOGLE_MAPS_EMBED_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("DB_POOL_SIZE", "")
    assert load_settings().db_pool_size == 10


def test_openrouter_key_is_needed_only_for_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    load_settings()
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    with pytest.raises(ConfigError, match="OPENROUTER_API_KEY"):
        load_settings()


def test_bucket_is_needed_only_for_gcs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "gcs")
    with pytest.raises(ConfigError, match="GCS_BUCKET"):
        load_settings()


@pytest.mark.parametrize("app_env", ["staging", "production"])
def test_a_deployed_app_refuses_http(monkeypatch: pytest.MonkeyPatch, app_env: str) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    with pytest.raises(ConfigError, match="APP_BASE_URL must start with https://"):
        load_settings()
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.test")
    assert load_settings().app_env == app_env


def test_unknown_app_env_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(ConfigError, match="APP_ENV"):
        load_settings()


def test_later_settings_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMAIL_DAILY_LIMIT", "12")
    monkeypatch.setenv("EMAIL_ONLY_TO", "tester@example.test")
    settings = load_settings()
    assert settings.email_daily_limit == 12
    assert settings.email_only_to == "tester@example.test"


@pytest.mark.parametrize("size", ["0", "-1"])
def test_pool_size_must_be_at_least_one(monkeypatch: pytest.MonkeyPatch, size: str) -> None:
    # SQLAlchemy reads 0 as "no limit".
    monkeypatch.setenv("DB_POOL_SIZE", size)
    with pytest.raises(ConfigError, match="DB_POOL_SIZE"):
        load_settings()


def test_database_url_must_use_asyncpg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:db-secret-value@db:5432/datiemo")
    with pytest.raises(ConfigError, match=r"DATABASE_URL must start with postgresql\+asyncpg://"):
        load_settings()


def test_base_url_must_be_a_web_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_BASE_URL", "app.example.test")
    with pytest.raises(ConfigError, match="APP_BASE_URL"):
        load_settings()


def test_errors_and_repr_never_show_values(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = repr(load_settings())
    monkeypatch.setenv("DB_POOL_SIZE", "not-a-number")
    with pytest.raises(ConfigError) as error:
        load_settings()
    shown += str(error.value)
    assert "DB_POOL_SIZE" in str(error.value)
    for value in ("link-secret-value", "db-secret-value", "not-a-number"):
        assert value not in shown


@pytest.mark.parametrize("name", ["LINK_SECRET", "APP_BASE_URL", "DATABASE_URL"])
def test_the_server_stops_with_a_plain_message(name: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "0"],
        cwd=API_DIR,
        env=server_env(**{name: ""}),
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1
    assert f"{name} is empty" in output
    assert "Traceback" not in output
    assert "secret-value" not in output
