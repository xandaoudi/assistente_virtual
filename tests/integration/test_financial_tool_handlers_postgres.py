import os
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.llm.base import LLMToolCall
from app.models import User
from app.repositories import TransactionRepository
from app.services import FinancialService
from app.tools.executor import ToolExecutionStatus, ToolExecutor
from app.tools.financial import FinancialToolHandlers
from app.tools.policy import PendingConfirmationStore, ToolCallContext, ToolPolicy
from app.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def create_authorized_decision(
    policy: ToolPolicy,
    context: ToolCallContext,
    name: str,
    arguments: dict[str, object],
):
    return policy.authorize(LLMToolCall(id=f"{name}-call", name=name, arguments=arguments), context)


@pytest.mark.integration
async def test_financial_tool_handlers_execute_authorized_calls_against_postgresql(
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

    user_id = uuid4()
    session = get_session_factory()()
    try:
        session.add(User(id=user_id, name="Usuário das tools"))
        session.commit()
        registry = ToolRegistry()
        policy = ToolPolicy(
            registry=registry,
            context_validator=MagicMock(),
            pending_confirmations=PendingConfirmationStore(),
        )
        context = ToolCallContext(user_id=user_id, conversation_id=uuid4())
        executor = ToolExecutor(
            registry,
            FinancialToolHandlers(FinancialService(TransactionRepository(session))).handlers(),
        )

        created = await executor.execute(
            create_authorized_decision(
                policy,
                context,
                "create_transaction",
                {
                    "type": "expense",
                    "amount": "85.00",
                    "description": "Almoço",
                    "category": "alimentacao",
                    "occurred_at": "2026-08-13T12:00:00-03:00",
                },
            )
        )
        listed = await executor.execute(
            create_authorized_decision(
                policy,
                context,
                "list_transactions",
                {"start_datetime": "2026-08-01T00:00:00-03:00"},
            )
        )
        summarized = await executor.execute(
            create_authorized_decision(
                policy,
                context,
                "financial_summary",
                {"start_datetime": "2026-08-01T00:00:00-03:00"},
            )
        )

        assert created.status is ToolExecutionStatus.SUCCESS
        assert created.data is not None
        assert listed.status is ToolExecutionStatus.SUCCESS
        assert listed.data == {"items": [created.data]}
        assert summarized.status is ToolExecutionStatus.SUCCESS
        assert summarized.data == {
            "income_total": "0.00",
            "expense_total": "85.00",
            "balance": "-85.00",
        }
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == user_id))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
