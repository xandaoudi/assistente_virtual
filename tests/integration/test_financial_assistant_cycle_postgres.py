import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall, LLMToolResultMessage
from app.models import INTERNAL_USER_ID, MessageRole, ToolCallStatus, User
from app.repositories import (
    ConversationRepository,
    MessageRepository,
    RepositoryError,
    ToolCallRepository,
    TransactionRepository,
    UserRepository,
)
from app.services import FinancialService
from app.tools.executor import ToolExecutor
from app.tools.financial import FinancialToolHandlers
from app.tools.policy import ConversationContextValidator, ToolPolicy
from app.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[2]
START_DATETIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def create_expense_tool_call() -> LLMResponse:
    return LLMResponse(
        tool_call=LLMToolCall(
            id="expense-call",
            name="create_transaction",
            arguments={
                "type": "expense",
                "amount": "85.00",
                "description": "Almoço",
                "category": "alimentacao",
                "occurred_at": "2026-08-13T12:00:00-03:00",
            },
        ),
        provider="fake",
        model="fake-model",
    )


class ExpenseCycleProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return create_expense_tool_call()
        return LLMResponse(
            text="Registrei a despesa de R$ 85,00 no almoço.",
            provider="fake",
            model="fake-model",
        )


class FailedExpenseCycleProvider(ExpenseCycleProvider):
    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return create_expense_tool_call()
        return LLMResponse(
            text="Não foi possível registrar a despesa.",
            provider="fake",
            model="fake-model",
        )


class FailingCommitTransactionRepository(TransactionRepository):
    def commit(self) -> None:
        self._session.rollback()
        raise RepositoryError("postgresql://app:secret@database")


def create_financial_service(
    session: Session,
    provider: LLMProvider,
    transaction_repository: TransactionRepository | None = None,
) -> AssistantService:
    conversation_repository = ConversationRepository(session)
    registry = ToolRegistry()
    transaction_repository = transaction_repository or TransactionRepository(session)
    handlers = FinancialToolHandlers(FinancialService(transaction_repository)).handlers()
    return AssistantService(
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
        tool_executor=ToolExecutor(registry, handlers),
        tool_call_repository=ToolCallRepository(session),
    )


@pytest.mark.integration
async def test_assistant_core_persists_a_financial_tool_cycle_and_final_response(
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

    provider = ExpenseCycleProvider()
    session = get_session_factory()()
    try:
        response = await create_financial_service(session, provider).receive_message(
            "Gastei R$ 85 no almoço.",
            request_id="expense-request-id",
        )
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            response.conversation_id
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(
            response.conversation_id
        )
        transactions = TransactionRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            start_datetime=START_DATETIME,
        )

        assert response.response == "Registrei a despesa de R$ 85,00 no almoço."
        assert [definition.name for definition in provider.requests[0].tools] == [
            registration.name for registration in ToolRegistry().registrations()
        ]
        assert provider.requests[1].tools == []
        assert len(provider.requests) == 2
        assert [message.role for message in messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        tool_result = LLMToolResultMessage.model_validate_json(messages[1].content)
        assert tool_result.result.status == "success"
        assert tool_result.result.result["data"]["amount"] == "85.00"
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in audits] == [
            "expense-request-id",
            "expense-request-id",
        ]
        assert [transaction.amount for transaction in transactions] == [Decimal("85.00")]
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_core_audits_financial_failure_without_persisting_a_transaction(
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

    provider = FailedExpenseCycleProvider()
    session = get_session_factory()()
    try:
        response = await create_financial_service(
            session,
            provider,
            transaction_repository=FailingCommitTransactionRepository(session),
        ).receive_message("Gastei R$ 85 no almoço.", request_id="failed-expense-request-id")
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        audits = ToolCallRepository(verification_session).list_for_conversation(
            response.conversation_id
        )
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            response.conversation_id
        )
        transactions = TransactionRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            start_datetime=START_DATETIME,
        )

        assert response.response == "Não foi possível registrar a despesa."
        assert len(provider.requests) == 2
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.ERROR,
        ]
        assert [audit.request_id for audit in audits] == [
            "failed-expense-request-id",
            "failed-expense-request-id",
        ]
        assert audits[-1].failure_classification == "transient"
        assert (
            LLMToolResultMessage.model_validate_json(messages[1].content).result.status == "error"
        )
        assert transactions == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
