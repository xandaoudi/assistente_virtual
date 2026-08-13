from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from google.genai import errors

import app.llm.gemini as gemini
from app.llm.base import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMInvalidResponseError,
    LLMMessage,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
    LLMToolDefinition,
    LLMToolResult,
    LLMToolResultMessage,
    LLMUnavailableError,
)
from app.llm.gemini import GEMINI_PROVIDER_NAME, GeminiProvider


def create_client(response: object | None = None) -> MagicMock:
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value=response)
    client.aio.aclose = AsyncMock()
    return client


def create_response(
    text: str = "Olá!",
    response_id: str | None = "response-1",
    usage_metadata: object | None = None,
    prompt_feedback: object | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        response_id=response_id,
        usage_metadata=usage_metadata,
        prompt_feedback=prompt_feedback,
    )


def create_request() -> LLMRequest:
    return LLMRequest(
        system_instruction="Responda em português.",
        messages=[
            LLMMessage(role="system", content="Seja conciso."),
            LLMMessage(role="user", content="Olá."),
            LLMMessage(role="assistant", content="Como posso ajudar?"),
        ],
    )


def test_provider_creates_gemini_client_with_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = create_client()
    client_constructor = MagicMock(return_value=client)
    monkeypatch.setattr(gemini.genai, "Client", client_constructor)

    GeminiProvider(api_key="secret-api-key", model="gemini-test")

    client_constructor.assert_called_once_with(api_key="secret-api-key")


async def test_generate_converts_request_and_normalizes_response() -> None:
    usage_metadata = SimpleNamespace(
        prompt_token_count=10,
        candidates_token_count=20,
        total_token_count=30,
    )
    client = create_client(create_response(usage_metadata=usage_metadata))
    provider = GeminiProvider(
        api_key="secret-api-key",
        model="gemini-test",
        timeout_seconds=12.5,
        client=client,
    )

    response = await provider.generate(create_request())

    assert response.text == "Olá!"
    assert response.provider == GEMINI_PROVIDER_NAME
    assert response.model == "gemini-test"
    assert response.request_id == "response-1"
    assert response.usage is not None
    assert response.usage.input_tokens == 10
    assert response.usage.output_tokens == 20
    assert response.usage.total_tokens == 30

    call = client.aio.models.generate_content.call_args
    assert call.kwargs["model"] == "gemini-test"
    assert [content.role for content in call.kwargs["contents"]] == ["user", "model"]
    assert [content.parts[0].text for content in call.kwargs["contents"]] == [
        "Olá.",
        "Como posso ajudar?",
    ]
    assert call.kwargs["config"].system_instruction == "Responda em português.\n\nSeja conciso."
    assert call.kwargs["config"].tools is None
    assert call.kwargs["config"].automatic_function_calling.disable is True


async def test_generate_converts_tools_and_returns_a_tool_call_without_executing_it() -> None:
    function_call = SimpleNamespace(
        id="call-1",
        name="list_transactions",
        args={"period": "current_month"},
    )
    response = create_response(text=None)
    response.function_calls = [function_call]
    client = create_client(response)
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=client)
    request = LLMRequest(
        messages=[LLMMessage(role="user", content="Quanto gastei este mes?")],
        tools=[
            LLMToolDefinition(
                name="list_transactions",
                description="Lista transacoes registradas.",
                parameters={
                    "type": "object",
                    "properties": {"period": {"type": "string"}},
                    "required": ["period"],
                },
            )
        ],
    )

    generated_response = await provider.generate(request)

    assert generated_response.is_tool_call is True
    assert generated_response.tool_call is not None
    assert generated_response.tool_call.id == "call-1"
    assert generated_response.tool_call.name == "list_transactions"
    assert generated_response.tool_call.arguments == {"period": "current_month"}
    tool = client.aio.models.generate_content.call_args.kwargs["config"].tools[0]
    assert tool.function_declarations[0].name == "list_transactions"
    assert tool.function_declarations[0].parameters is not None
    client.aio.models.generate_content.assert_awaited_once()


async def test_generate_converts_a_tool_result_message_for_gemini_continuation() -> None:
    client = create_client(create_response())
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=client)
    request = LLMRequest(
        messages=[
            LLMMessage(role="user", content="Quanto gastei este mes?"),
            LLMToolResultMessage(
                tool_call_id="call-1",
                tool_name="financial_summary",
                result=LLMToolResult(status="success", result={"total": "85.00"}),
            ),
        ]
    )

    await provider.generate(request)

    result_content = client.aio.models.generate_content.call_args.kwargs["contents"][1]
    function_response = result_content.parts[0].function_response
    assert result_content.role == "user"
    assert function_response.id == "call-1"
    assert function_response.name == "financial_summary"
    assert function_response.response == {
        "output": {"status": "success", "result": {"total": "85.00"}}
    }


@pytest.mark.parametrize(
    "function_calls",
    [
        [SimpleNamespace(id=None, name="list_transactions", args={"period": "month"})],
        [SimpleNamespace(id="call-1", name="list_transactions", args={})],
        [SimpleNamespace(id="call-1", name="invalid tool", args={"period": "month"})],
        [
            SimpleNamespace(id="call-1", name="list_transactions", args={"period": "month"}),
            SimpleNamespace(id="call-2", name="financial_summary", args={"period": "month"}),
        ],
    ],
)
async def test_generate_rejects_malformed_or_unsupported_tool_calls(function_calls: object) -> None:
    response = create_response(text=None)
    response.function_calls = function_calls
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=create_client(response))

    with pytest.raises(LLMInvalidResponseError):
        await provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Ola")]))


@pytest.mark.parametrize(
    ("code", "error_type"),
    [
        (400, LLMConfigurationError),
        (401, LLMAuthenticationError),
        (403, LLMAuthenticationError),
        (429, LLMRateLimitError),
        (504, LLMTimeoutError),
        (503, LLMUnavailableError),
    ],
)
async def test_generate_normalizes_gemini_api_errors(
    code: int, error_type: type[Exception]
) -> None:
    api_key = "secret-api-key-that-must-not-appear"
    client = create_client()
    client.aio.models.generate_content.side_effect = errors.APIError(
        code,
        {"error": {"message": api_key}},
    )
    provider = GeminiProvider(api_key=api_key, model="gemini-test", client=client)

    with pytest.raises(error_type) as captured_error:
        await provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Olá")]))

    assert api_key not in str(captured_error.value)


async def test_generate_normalizes_timeout_and_transport_errors() -> None:
    request = LLMRequest(messages=[LLMMessage(role="user", content="Olá")])
    timeout_client = create_client()
    timeout_client.aio.models.generate_content.side_effect = TimeoutError()
    timeout_provider = GeminiProvider(api_key="secret", model="gemini-test", client=timeout_client)

    with pytest.raises(LLMTimeoutError):
        await timeout_provider.generate(request)

    unavailable_client = create_client()
    unavailable_client.aio.models.generate_content.side_effect = httpx.ConnectError("network")
    unavailable_provider = GeminiProvider(
        api_key="secret",
        model="gemini-test",
        client=unavailable_client,
    )

    with pytest.raises(LLMUnavailableError):
        await unavailable_provider.generate(request)


@pytest.mark.parametrize(
    "response",
    [
        create_response(text=" "),
        create_response(prompt_feedback=SimpleNamespace(block_reason="SAFETY")),
        SimpleNamespace(text=None, response_id=None, usage_metadata=None, prompt_feedback=None),
    ],
)
async def test_generate_rejects_blocked_or_empty_responses(response: object) -> None:
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=create_client(response))

    with pytest.raises(LLMInvalidResponseError):
        await provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Olá")]))


async def test_generate_rejects_tool_messages_without_calling_the_sdk() -> None:
    client = create_client(create_response())
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=client)
    request = LLMRequest(messages=[LLMMessage(role="tool", content="Resultado")])

    with pytest.raises(LLMConfigurationError, match="tool"):
        await provider.generate(request)

    client.aio.models.generate_content.assert_not_called()


async def test_close_releases_async_and_sync_client_resources_once() -> None:
    client = create_client(create_response())
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=client)

    await provider.close()
    await provider.close()

    client.aio.aclose.assert_awaited_once_with()
    client.close.assert_called_once_with()


async def test_closed_provider_rejects_new_requests() -> None:
    provider = GeminiProvider(api_key="secret", model="gemini-test", client=create_client())
    await provider.close()

    with pytest.raises(LLMUnavailableError, match="encerrado"):
        await provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Olá")]))


@pytest.mark.parametrize(
    ("api_key", "model", "timeout_seconds"),
    [("", "gemini-test", 30), ("secret", " ", 30), ("secret", "gemini-test", 0)],
)
def test_provider_rejects_invalid_configuration(
    api_key: str, model: str, timeout_seconds: float
) -> None:
    with pytest.raises(LLMConfigurationError):
        GeminiProvider(api_key=api_key, model=model, timeout_seconds=timeout_seconds)
