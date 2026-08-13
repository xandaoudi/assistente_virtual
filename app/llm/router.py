from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from app.config import Settings, get_settings
from app.llm.base import LLMConfigurationError, LLMProvider
from app.llm.gemini import GeminiProvider

ProviderFactory = Callable[[str, str, float], LLMProvider]


def create_llm_provider(
    settings: Settings,
    provider_factory: ProviderFactory | None = None,
) -> LLMProvider:
    if settings.llm_provider != "gemini":
        raise LLMConfigurationError("Nenhum provider LLM suportado foi configurado.")
    if settings.llm_model is None or settings.llm_api_key is None:
        raise LLMConfigurationError("A configuração do provider Gemini está incompleta.")

    factory = provider_factory or GeminiProvider
    return factory(
        settings.llm_api_key.get_secret_value(),
        settings.llm_model,
        settings.llm_timeout_seconds,
    )


@lru_cache
def get_llm_provider() -> LLMProvider:
    return create_llm_provider(get_settings())


async def close_llm_provider() -> None:
    if not get_llm_provider.cache_info().currsize:
        return

    try:
        await get_llm_provider().close()
    finally:
        get_llm_provider.cache_clear()
