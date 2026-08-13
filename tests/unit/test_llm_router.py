from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

import app.llm.router as router
from app.config import Settings, get_settings
from app.llm.base import LLMConfigurationError, LLMMessage, LLMProvider, LLMRequest, LLMResponse

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


class FakeLLMProvider(LLMProvider):
    def __init__(self) -> None:
        self.close = AsyncMock()

    async def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(text="Resposta", provider="fake", model="fake-model")


@pytest.fixture(autouse=True)
def clear_provider_caches() -> None:
    get_settings.cache_clear()
    router.get_llm_provider.cache_clear()
    yield
    get_settings.cache_clear()
    router.get_llm_provider.cache_clear()


def create_gemini_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini-test")
    monkeypatch.setenv("LLM_API_KEY", "test-api-key")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")
    return Settings(_env_file=None)


def test_create_llm_provider_selects_gemini_with_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = create_gemini_settings(monkeypatch)
    provider = FakeLLMProvider()
    factory = MagicMock(return_value=provider)

    result = router.create_llm_provider(settings, provider_factory=factory)

    assert result is provider
    factory.assert_called_once_with("test-api-key", "gemini-test", 12.5)


@pytest.mark.parametrize("provider", [None, "unsupported"])
def test_create_llm_provider_rejects_unsupported_provider(
    monkeypatch: pytest.MonkeyPatch, provider: str | None
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    settings = Settings(_env_file=None)
    if provider is not None:
        settings = Settings.model_construct(
            database_url=settings.database_url,
            llm_provider=provider,
            llm_model="model",
            llm_api_key=SecretStr("api-key"),
        )

    with pytest.raises(LLMConfigurationError, match="Nenhum provider"):
        router.create_llm_provider(settings)


def test_create_llm_provider_rejects_incomplete_gemini_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    settings = Settings.model_construct(
        database_url=Settings(_env_file=None).database_url,
        llm_provider="gemini",
        llm_model=None,
        llm_api_key=None,
    )

    with pytest.raises(LLMConfigurationError, match="incompleta"):
        router.create_llm_provider(settings)


def test_get_llm_provider_reuses_one_instance_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    create_gemini_settings(monkeypatch)
    provider = FakeLLMProvider()
    factory = MagicMock(return_value=provider)
    monkeypatch.setattr(router, "create_llm_provider", factory)

    first_provider = router.get_llm_provider()
    second_provider = router.get_llm_provider()

    assert first_provider is provider
    assert second_provider is provider
    factory.assert_called_once_with(get_settings())


async def test_close_llm_provider_releases_resources_and_clears_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_gemini_settings(monkeypatch)
    provider = FakeLLMProvider()
    monkeypatch.setattr(router, "create_llm_provider", lambda settings: provider)
    router.get_llm_provider()

    await router.close_llm_provider()

    provider.close.assert_awaited_once_with()
    assert router.get_llm_provider.cache_info().currsize == 0


async def test_close_llm_provider_does_not_create_an_unused_provider() -> None:
    await router.close_llm_provider()

    assert router.get_llm_provider.cache_info().currsize == 0


async def test_fake_provider_works_without_network() -> None:
    provider = FakeLLMProvider()

    response = await provider.generate(
        LLMRequest(messages=[LLMMessage(role="user", content="Olá")])
    )

    assert response.provider == "fake"
