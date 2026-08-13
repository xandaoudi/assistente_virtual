import pytest
from pydantic import ValidationError

from app.llm.base import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMError,
    LLMInvalidResponseError,
    LLMMessage,
    LLMProvider,
    LLMRateLimitError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUsage,
)


class FakeLLMProvider(LLMProvider):
    async def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            text=request.messages[-1].content,
            provider="fake",
            model="fake-model",
        )


def test_request_accepts_typed_messages_and_system_instruction() -> None:
    request = LLMRequest(
        system_instruction="Responda em português.",
        messages=[
            LLMMessage(role="system", content="Contexto interno."),
            LLMMessage(role="user", content="Olá."),
            LLMMessage(role="tool", content="Resultado futuro."),
        ],
    )

    assert request.system_instruction == "Responda em português."
    assert [message.role for message in request.messages] == ["system", "user", "tool"]


@pytest.mark.parametrize(
    "factory",
    [
        lambda: LLMMessage(role="user", content=" "),
        lambda: LLMRequest(messages=[]),
        lambda: LLMRequest(
            messages=[LLMMessage(role="user", content="Olá")], system_instruction=" "
        ),
        lambda: LLMResponse(text=" ", provider="fake", model="fake-model"),
        lambda: LLMResponse(text="Olá", provider=" ", model="fake-model"),
        lambda: LLMResponse(text="Olá", provider="fake", model="fake-model", request_id=" "),
        lambda: LLMUsage(input_tokens=-1),
    ],
)
def test_types_reject_invalid_values(factory: object) -> None:
    with pytest.raises(ValidationError):
        factory()


async def test_provider_contract_can_be_implemented_by_a_fake() -> None:
    provider = FakeLLMProvider()
    request = LLMRequest(messages=[LLMMessage(role="user", content="Olá")])

    response = await provider.generate(request)
    await provider.close()

    assert response == LLMResponse(text="Olá", provider="fake", model="fake-model")


def test_provider_contract_cannot_be_instantiated_directly() -> None:
    with pytest.raises(TypeError):
        LLMProvider()


def test_llm_errors_share_a_common_base() -> None:
    errors = [
        LLMConfigurationError,
        LLMAuthenticationError,
        LLMRateLimitError,
        LLMTimeoutError,
        LLMUnavailableError,
        LLMInvalidResponseError,
    ]

    assert all(issubclass(error, LLMError) for error in errors)
