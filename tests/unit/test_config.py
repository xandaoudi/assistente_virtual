import pytest
from pydantic import ValidationError

from app.config import ConfigurationError, Settings, get_settings

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


def test_settings_uses_default_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)

    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.timezone == "America/Sao_Paulo"
    assert settings.log_level == "INFO"
    assert settings.database_url_string == VALID_DATABASE_URL
    assert settings.telegram_bot_token is None
    assert settings.llm_api_key is None


def test_settings_reads_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("APP_ENV", "TEST")
    monkeypatch.setenv("TIMEZONE", "Europe/Lisbon")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", "123456")
    monkeypatch.setenv("LLM_PROVIDER", "groq")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.timezone == "Europe/Lisbon"
    assert settings.log_level == "DEBUG"
    assert settings.telegram_allowed_user_id == 123456
    assert settings.llm_provider == "groq"


def test_settings_allows_empty_optional_integration_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", "")
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_API_KEY", "")

    settings = Settings(_env_file=None)

    assert settings.telegram_bot_token is None
    assert settings.telegram_allowed_user_id is None
    assert settings.llm_provider is None
    assert settings.llm_model is None
    assert settings.llm_api_key is None


def test_settings_rejects_missing_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_settings_rejects_invalid_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("TIMEZONE", "invalid/timezone")

    with pytest.raises(ValidationError, match="TIMEZONE deve ser um identificador IANA válido"):
        Settings(_env_file=None)


def test_get_settings_reports_clear_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ConfigurationError, match="Defina DATABASE_URL"):
        get_settings()

    get_settings.cache_clear()
