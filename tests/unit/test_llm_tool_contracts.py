import pytest
from pydantic import ValidationError

from app.llm.base import (
    LLMMessage,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    LLMToolResult,
    LLMToolResultMessage,
)


def test_request_accepts_internal_tool_definitions_and_structured_result_messages() -> None:
    definition = LLMToolDefinition(
        name="list_transactions",
        description="Lista transações no período solicitado.",
        parameters={
            "type": "object",
            "properties": {"period": {"type": "string"}},
        },
    )
    result_message = LLMToolResultMessage(
        tool_call_id="call-1",
        tool_name="list_transactions",
        result=LLMToolResult(status="success", result={"items": [], "total": 0}),
    )

    request = LLMRequest(
        messages=[LLMMessage(role="user", content="Liste minhas transações."), result_message],
        tools=[definition],
    )

    assert request.tools == [definition]
    assert request.messages[1] == result_message
    assert result_message.result.result == {"items": [], "total": 0}


def test_response_represents_a_final_text_or_a_tool_call() -> None:
    text_response = LLMResponse(text="Resposta final.", provider="fake", model="fake-model")
    tool_response = LLMResponse(
        tool_call=LLMToolCall(
            id="call-1",
            name="list_transactions",
            arguments={"period": "this_month"},
        ),
        provider="fake",
        model="fake-model",
    )

    assert text_response.is_text_response is True
    assert text_response.is_tool_call is False
    assert tool_response.is_text_response is False
    assert tool_response.is_tool_call is True
    assert tool_response.tool_call is not None
    assert tool_response.tool_call.name == "list_transactions"


@pytest.mark.parametrize(
    "factory",
    [
        lambda: LLMToolDefinition(
            name="Invalid Tool", description="Descrição", parameters={"type": "object"}
        ),
        lambda: LLMToolDefinition(
            name="valid_tool", description=" ", parameters={"type": "object"}
        ),
        lambda: LLMToolDefinition(name="valid_tool", description="Descrição", parameters={}),
        lambda: LLMToolCall(id=" ", name="valid_tool", arguments={"value": 1}),
        lambda: LLMToolCall(id="call-1", name="Invalid Tool", arguments={"value": 1}),
        lambda: LLMToolCall(id="call-1", name="valid_tool", arguments={}),
        lambda: LLMToolResultMessage(
            tool_call_id=" ",
            tool_name="valid_tool",
            result=LLMToolResult(status="success", result={"ok": True}),
        ),
        lambda: LLMRequest(
            messages=[LLMMessage(role="user", content="Olá")],
            tools=[
                LLMToolDefinition(
                    name="valid_tool",
                    description="Descrição",
                    parameters={"type": "object"},
                ),
                LLMToolDefinition(
                    name="valid_tool",
                    description="Outra descrição",
                    parameters={"type": "object"},
                ),
            ],
        ),
        lambda: LLMResponse(
            text="Resposta",
            tool_call=LLMToolCall(id="call-1", name="valid_tool", arguments={"value": 1}),
            provider="fake",
            model="fake-model",
        ),
        lambda: LLMResponse(provider="fake", model="fake-model"),
    ],
)
def test_tool_contracts_reject_invalid_values(factory: object) -> None:
    with pytest.raises(ValidationError):
        factory()
