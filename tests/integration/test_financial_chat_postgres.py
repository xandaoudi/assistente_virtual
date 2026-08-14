import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

import app.main as main_module
from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.dependencies import get_assistant_service
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall
from app.models import INTERNAL_USER_ID, ToolCallStatus, User
from app.repositories import (
    ConversationRepository,
    MessageRepository,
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
START_DATETIME = datetime(2026, 8, 1, tzinfo=timezone.utc)


class FinancialChatProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []
        self._responses = [
            LLMResponse(text="Olá! Como posso ajudar?", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="expense-call",
                    name="create_transaction",
                    arguments={
                        "type": "expense",
                        "amount": "92.00",
                        "description": "Supermercado",
                        "category": "mercado",
                        "occurred_at": "2026-08-14T10:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="Registrei a despesa de R$ 92,00.", provider="fake", model="fake-model"
            ),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="income-call",
                    name="create_transaction",
                    arguments={
                        "type": "income",
                        "amount": "5000.00",
                        "description": "Salário",
                        "category": "salario",
                        "occurred_at": "2026-08-14T12:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="Registrei a receita de R$ 5.000,00.", provider="fake", model="fake-model"
            ),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="list-call",
                    name="list_transactions",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="Encontrei duas transações no período.", provider="fake", model="fake-model"
            ),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="summary-call",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="O saldo no período é R$ 4.908,00.", provider="fake", model="fake-model"
            ),
        ]

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def create_financial_service(session: Session, provider: LLMProvider) -> AssistantService:
    conversation_repository = ConversationRepository(session)
    registry = ToolRegistry()
    handlers = FinancialToolHandlers(FinancialService(TransactionRepository(session))).handlers()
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
async def test_chat_endpoint_supports_financial_operations_and_preserves_request_context(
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
    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: SimpleNamespace(llm_provider=None, chat_message_max_length=4000),
    )
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = FinancialChatProvider()
    session = get_session_factory()()
    application = main_module.create_app()
    application.dependency_overrides[get_assistant_service] = lambda: create_financial_service(
        session, provider
    )
    request_ids: list[str] = []
    conversation_id: UUID | None = None

    try:
        async with application.router.lifespan_context(application):
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:

                async def send_message(message: str, conversation: UUID | None = None):
                    request_id = str(uuid4())
                    request_ids.append(request_id)
                    payload: dict[str, str] = {"message": message}
                    if conversation is not None:
                        payload["conversation_id"] = str(conversation)
                    response = await client.post(
                        "/api/v1/chat",
                        json=payload,
                        headers={"X-Request-ID": request_id},
                    )
                    assert response.status_code == 200
                    assert response.headers["X-Request-ID"] == request_id
                    return response

                normal_response = await send_message("Olá")
                conversation_id = UUID(normal_response.json()["conversation_id"])
                expense_response = await send_message(
                    "Gastei R$ 92 no supermercado.", conversation_id
                )
                income_response = await send_message("Recebi R$ 5000 de salário.", conversation_id)
                listing_response = await send_message("Liste minhas transações.", conversation_id)
                summary_response = await send_message("Qual o meu resumo?", conversation_id)
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        transactions = TransactionRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            start_datetime=START_DATETIME,
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(conversation_id)

        assert normal_response.json()["response"] == "Olá! Como posso ajudar?"
        assert expense_response.json()["conversation_id"] == str(conversation_id)
        assert income_response.json()["conversation_id"] == str(conversation_id)
        assert listing_response.json()["conversation_id"] == str(conversation_id)
        assert summary_response.json()["conversation_id"] == str(conversation_id)
        assert [transaction.type.value for transaction in transactions] == ["expense", "income"]
        assert [str(transaction.amount) for transaction in transactions] == ["92.00", "5000.00"]
        assert [audit.tool_name for audit in audits] == [
            "create_transaction",
            "create_transaction",
            "create_transaction",
            "create_transaction",
            "list_transactions",
            "list_transactions",
            "financial_summary",
            "financial_summary",
        ]
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in audits] == [
            request_ids[1],
            request_ids[1],
            request_ids[2],
            request_ids[2],
            request_ids[3],
            request_ids[3],
            request_ids[4],
            request_ids[4],
        ]
        assert provider._responses == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
