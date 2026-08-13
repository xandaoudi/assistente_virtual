import os

import pytest

from app.config import Settings
from app.llm.base import LLMMessage, LLMRequest
from app.llm.gemini import GeminiProvider

RUN_GEMINI_LIVE_TEST = os.getenv("RUN_GEMINI_LIVE_TEST") == "1"

pytestmark = pytest.mark.gemini_live


@pytest.mark.skipif(
    not RUN_GEMINI_LIVE_TEST,
    reason="Defina RUN_GEMINI_LIVE_TEST=1 com LLM_PROVIDER=gemini configurado.",
)
async def test_gemini_provider_generates_a_real_response() -> None:
    settings = Settings()
    if (
        settings.llm_provider != "gemini"
        or settings.llm_api_key is None
        or settings.llm_model is None
    ):
        pytest.skip("Configure LLM_PROVIDER=gemini, LLM_MODEL e LLM_API_KEY.")

    provider = GeminiProvider(
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_seconds=30,
    )
    try:
        response = await provider.generate(
            LLMRequest(messages=[LLMMessage(role="user", content="Responda apenas: pronto")])
        )
    finally:
        await provider.close()

    assert response.text.strip()
    assert response.provider == "gemini"
    assert response.model == settings.llm_model
