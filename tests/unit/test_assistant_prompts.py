from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.assistant.prompts import SYSTEM_PROMPT, SYSTEM_PROMPT_VERSION, build_llm_request
from app.llm.base import LLMMessage, LLMToolDefinition, LLMToolResult, LLMToolResultMessage
from app.models import Message, MessageRole


def create_message(role: MessageRole, content: str) -> Message:
    return Message(conversation_id=uuid4(), role=role, content=content)


def test_system_prompt_defines_portuguese_safe_tool_behavior() -> None:
    assert SYSTEM_PROMPT_VERSION == "sprint3-v1"
    assert "portugues do Brasil" in SYSTEM_PROMPT
    assert "Nao invente" in SYSTEM_PROMPT
    assert "ferramentas declaradas" in SYSTEM_PROMPT
    assert "PIX" in SYSTEM_PROMPT


def test_build_llm_request_uses_controlled_time_timezone_and_declared_tools() -> None:
    definition = LLMToolDefinition(
        name="list_transactions",
        description="Lista transacoes.",
        parameters={"type": "object", "properties": {"start_datetime": {"type": "string"}}},
    )
    request = build_llm_request(
        messages=[create_message(MessageRole.USER, "Ola")],
        timezone="America/Sao_Paulo",
        context_message_limit=20,
        tools=[definition],
        now=datetime(2026, 8, 13, 15, 30, tzinfo=ZoneInfo("UTC")),
    )

    assert request.system_instruction is not None
    assert "2026-08-13T12:30:00-03:00" in request.system_instruction
    assert "Timezone: America/Sao_Paulo" in request.system_instruction
    assert request.messages == [LLMMessage(role="user", content="Ola")]
    assert request.tools == [definition]


def test_build_llm_request_converts_persisted_tool_results_to_internal_contracts() -> None:
    tool_message = LLMToolResultMessage(
        tool_call_id="call-1",
        tool_name="financial_summary",
        result=LLMToolResult(status="success", result={"data": {"expense_total": "85.00"}}),
    )
    request = build_llm_request(
        messages=[
            create_message(MessageRole.USER, "Quanto gastei?"),
            create_message(MessageRole.TOOL, tool_message.model_dump_json()),
        ],
        timezone="America/Sao_Paulo",
        context_message_limit=20,
    )

    assert request.messages == [
        LLMMessage(role="user", content="Quanto gastei?"),
        tool_message,
    ]


def test_build_llm_request_uses_only_recent_messages_within_limit() -> None:
    messages = [
        create_message(MessageRole.USER, "Primeira"),
        create_message(MessageRole.ASSISTANT, "Segunda"),
        create_message(MessageRole.USER, "Terceira"),
    ]

    request = build_llm_request(
        messages=messages,
        timezone="America/Sao_Paulo",
        context_message_limit=2,
        now=datetime(2026, 8, 13, 9, 0, tzinfo=ZoneInfo("America/Sao_Paulo")),
    )

    assert [(message.role, message.content) for message in request.messages] == [
        ("assistant", "Segunda"),
        ("user", "Terceira"),
    ]


@pytest.mark.parametrize("limit", [0, -1])
def test_build_llm_request_rejects_invalid_context_limit(limit: int) -> None:
    with pytest.raises(ValueError, match="maior que zero"):
        build_llm_request(
            messages=[create_message(MessageRole.USER, "Ola")],
            timezone="America/Sao_Paulo",
            context_message_limit=limit,
        )


def test_build_llm_request_rejects_invalid_timezone() -> None:
    with pytest.raises(ValueError, match="identificador IANA"):
        build_llm_request(
            messages=[create_message(MessageRole.USER, "Ola")],
            timezone="invalid/timezone",
            context_message_limit=20,
        )


def test_build_llm_request_rejects_a_naive_reference_time() -> None:
    with pytest.raises(ValueError, match="deve possuir timezone"):
        build_llm_request(
            messages=[create_message(MessageRole.USER, "Ola")],
            timezone="America/Sao_Paulo",
            context_message_limit=20,
            now=datetime(2026, 8, 13, 9, 0),
        )
