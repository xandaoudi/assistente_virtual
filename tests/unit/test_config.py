import pytest
from pydantic import ValidationError

import app.config as config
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
    assert settings.reminder_notification_adapter == "fake"
    assert settings.reminder_scheduler_enabled is False
    assert settings.reminder_scheduler_interval_seconds == 60
    assert settings.llm_api_key is None
    assert settings.llm_timeout_seconds == 30
    assert settings.conversation_context_message_limit == 20
    assert settings.chat_message_max_length == 4000


def test_settings_reads_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("APP_ENV", "TEST")
    monkeypatch.setenv("TIMEZONE", "Europe/Lisbon")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", "123456")
    monkeypatch.setenv("REMINDER_NOTIFICATION_ADAPTER", "fake")
    monkeypatch.setenv("REMINDER_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("REMINDER_SCHEDULER_INTERVAL_SECONDS", "120")
    monkeypatch.setenv("LLM_PROVIDER", "GEMINI")
    monkeypatch.setenv("LLM_MODEL", "gemini-test")
    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("CONVERSATION_CONTEXT_MESSAGE_LIMIT", "15")
    monkeypatch.setenv("CHAT_MESSAGE_MAX_LENGTH", "1200")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.timezone == "Europe/Lisbon"
    assert settings.log_level == "DEBUG"
    assert settings.telegram_allowed_user_id == 123456
    assert settings.reminder_notification_adapter == "fake"
    assert settings.reminder_scheduler_enabled is True
    assert settings.reminder_scheduler_interval_seconds == 120
    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "gemini-test"
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "test-api-key"
    assert settings.llm_timeout_seconds == 12.5
    assert settings.conversation_context_message_limit == 15
    assert settings.chat_message_max_length == 1200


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


@pytest.mark.parametrize(
    ("model", "api_key"),
    [(None, "test-api-key"), ("gemini-test", None), ("", "test-api-key"), ("gemini-test", "")],
)
def test_settings_requires_model_and_api_key_for_gemini(
    monkeypatch: pytest.MonkeyPatch, model: str | None, api_key: str | None
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    if model is not None:
        monkeypatch.setenv("LLM_MODEL", model)
    else:
        monkeypatch.delenv("LLM_MODEL", raising=False)
    if api_key is not None:
        monkeypatch.setenv("LLM_API_KEY", api_key)
    else:
        monkeypatch.delenv("LLM_API_KEY", raising=False)

    with pytest.raises(ValidationError, match="LLM_MODEL e LLM_API_KEY são obrigatórios"):
        Settings(_env_file=None)


def test_settings_rejects_unknown_llm_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LLM_PROVIDER", "groq")

    with pytest.raises(ValidationError, match="llm_provider"):
        Settings(_env_file=None)


@pytest.mark.parametrize("timeout", ["0", "-1", "120.1"])
def test_settings_rejects_invalid_llm_timeout(
    monkeypatch: pytest.MonkeyPatch, timeout: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", timeout)

    with pytest.raises(ValidationError, match="llm_timeout_seconds"):
        Settings(_env_file=None)


@pytest.mark.parametrize("limit", ["0", "-1", "101"])
def test_settings_rejects_invalid_conversation_context_message_limit(
    monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("CONVERSATION_CONTEXT_MESSAGE_LIMIT", limit)

    with pytest.raises(ValidationError, match="conversation_context_message_limit"):
        Settings(_env_file=None)


@pytest.mark.parametrize("limit", ["0", "-1", "10001"])
def test_settings_rejects_invalid_chat_message_max_length(
    monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("CHAT_MESSAGE_MAX_LENGTH", limit)

    with pytest.raises(ValidationError, match="chat_message_max_length"):
        Settings(_env_file=None)


def test_get_settings_reports_clear_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "Settings", lambda: Settings(_env_file=None))
    get_settings.cache_clear()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ConfigurationError, match="Defina DATABASE_URL"):
        get_settings()

    get_settings.cache_clear()


def test_get_settings_does_not_expose_llm_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    api_key = "test-api-key-that-must-not-appear"
    monkeypatch.setattr(config, "Settings", lambda: Settings(_env_file=None))
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", api_key)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    with pytest.raises(ConfigurationError) as captured_error:
        get_settings()

    assert api_key not in str(captured_error.value)
    assert "LLM_MODEL" in str(captured_error.value)

    get_settings.cache_clear()
