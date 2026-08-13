import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall, LLMToolResultMessage
from app.models import INTERNAL_USER_ID, MessageRole, ToolCallStatus, User
from app.repositories import (
    ConversationRepository,
    MessageRepository,
    ToolCallRepository,
    UserRepository,
)
from app.tools.executor import ToolExecutor
from app.tools.policy import ConversationContextValidator, PendingConfirmationStore, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.schemas import AppointmentData, FinancialSummaryResult

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ToolCycleProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            )
        return LLMResponse(text="Voce gastou R$ 85,00.", provider="fake", model="fake-model")


class ConfirmationProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_appointment",
                    arguments={"appointment_id": "appointment-1"},
                ),
                provider="fake",
                model="fake-model",
            )
        return LLMResponse(text="O compromisso foi cancelado.", provider="fake", model="fake-model")


@pytest.mark.integration
async def test_assistant_service_persists_the_complete_tool_cycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = ToolCycleProvider()
    session = get_session_factory()()
    try:
        conversation_repository = ConversationRepository(session)
        registry = ToolRegistry()
        service = AssistantService(
            provider=provider,
            user_repository=UserRepository(session),
            conversation_repository=conversation_repository,
            message_repository=MessageRepository(session, context_message_limit=10),
            timezone="America/Sao_Paulo",
            context_message_limit=10,
            tool_registry=registry,
            tool_policy=ToolPolicy(
                registry=registry,
                context_validator=ConversationContextValidator(conversation_repository),
            ),
            tool_executor=ToolExecutor(
                registry,
                {
                    "financial_summary": lambda _: FinancialSummaryResult(
                        income_total="0.00",
                        expense_total="85.00",
                        balance="-85.00",
                    )
                },
            ),
            tool_call_repository=ToolCallRepository(session),
        )

        response = await service.receive_message("Quanto gastei?", request_id="request-id")
        conversation_id = response.conversation_id
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    verification_session = get_session_factory()()
    try:
        persisted_conversation = ConversationRepository(verification_session).get_for_user(
            conversation_id,
            INTERNAL_USER_ID,
        )
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            conversation_id
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(conversation_id)

        assert response.response == "Voce gastou R$ 85,00."
        assert persisted_conversation.id == conversation_id
        assert [message.role for message in messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        persisted_tool_result = LLMToolResultMessage.model_validate_json(messages[1].content)
        assert persisted_tool_result.result.status == "success"
        assert [record.status for record in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [record.request_id for record in audits] == ["request-id", "request-id"]
        assert [record.failure_classification for record in audits] == [None, None]
        assert provider.requests[1].tools == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_service_persists_and_confirms_an_ambiguous_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Define TEST_DATABASE_URL to run PostgreSQL integration tests.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = ConfirmationProvider()
    executed_calls: list[str] = []
    session = get_session_factory()()
    try:
        conversation_repository = ConversationRepository(session)
        registry = ToolRegistry()
        service = AssistantService(
            provider=provider,
            user_repository=UserRepository(session),
            conversation_repository=conversation_repository,
            message_repository=MessageRepository(session, context_message_limit=10),
            timezone="America/Sao_Paulo",
            context_message_limit=10,
            tool_registry=registry,
            tool_policy=ToolPolicy(
                registry=registry,
                context_validator=ConversationContextValidator(conversation_repository),
                pending_confirmations=PendingConfirmationStore(),
            ),
            tool_executor=ToolExecutor(
                registry,
                {
                    "cancel_appointment": lambda _: (
                        executed_calls.append("cancel_appointment")
                        or AppointmentData(
                            appointment_id="appointment-1",
                            title="Consulta",
                            start_datetime="2026-08-14T09:00:00-03:00",
                        )
                    )
                },
            ),
            tool_call_repository=ToolCallRepository(session),
        )

        pending = await service.receive_message("Cancele a consulta", request_id="pending-id")
        assert pending.confirmation_id is not None
        assert executed_calls == []

        completed = await service.receive_message(
            "confirmo",
            conversation_id=pending.conversation_id,
            confirmation_id=pending.confirmation_id,
            request_id="confirmation-id",
        )
    finally:
        session.close()

    verification_session = get_session_factory()()
    try:
        audits = ToolCallRepository(verification_session).list_for_conversation(
            pending.conversation_id
        )

        assert completed.response == "O compromisso foi cancelado."
        assert executed_calls == ["cancel_appointment"]
        assert [audit.status for audit in audits] == [
            ToolCallStatus.PENDING_CONFIRMATION,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in audits] == [
            "pending-id",
            "confirmation-id",
            "confirmation-id",
        ]
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
