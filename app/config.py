from __future__ import annotations

from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    Field,
    PostgresDsn,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        env_prefix="",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    timezone: str = "America/Sao_Paulo"
    database_url: PostgresDsn
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    telegram_bot_token: SecretStr | None = None
    telegram_allowed_user_id: int | None = None
    reminder_notification_adapter: Literal["fake"] = "fake"
    reminder_scheduler_enabled: bool = False
    reminder_scheduler_interval_seconds: int = Field(default=60, ge=10, le=3600)
    llm_provider: Literal["gemini"] | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0, le=120)
    conversation_context_message_limit: int = Field(default=20, ge=1, le=100)
    chat_message_max_length: int = Field(default=4000, ge=1, le=10000)

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("llm_provider", mode="before")
    @classmethod
    def normalize_llm_provider(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("llm_model", "llm_api_key", mode="before")
    @classmethod
    def normalize_llm_configuration(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("TIMEZONE deve ser um identificador IANA válido.") from error
        return value

    @model_validator(mode="after")
    def validate_gemini_configuration(self) -> Settings:
        if self.llm_provider != "gemini":
            return self

        api_key = self.llm_api_key.get_secret_value() if self.llm_api_key else ""
        if not self.llm_model or not api_key:
            raise ValueError("LLM_MODEL e LLM_API_KEY são obrigatórios quando LLM_PROVIDER=gemini.")
        return self

    @property
    def database_url_string(self) -> str:
        return str(self.database_url)


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        raise ConfigurationError(
            "Configuração inválida. Defina DATABASE_URL e, quando LLM_PROVIDER=gemini, "
            "LLM_MODEL e LLM_API_KEY."
        ) from error
