from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.config import get_settings
from app.dependencies import get_assistant_service
from app.llm.base import LLMToolCall
from app.repositories import RepositoryError
from app.services import FinancialService
from app.tools.executor import ToolExecutionStatus, ToolExecutor, ToolFailureClassification
from app.tools.financial import FinancialToolHandlers
from app.tools.observability import ToolMetrics, ToolObservability
from app.tools.policy import PendingConfirmationStore, ToolCallContext, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.schemas import FinancialSummaryResult, TransactionData, TransactionListResult

CONTEXT = ToolCallContext(user_id=uuid4(), conversation_id=uuid4())


def create_authorized_decision(name: str, arguments: dict[str, object]):
    registry = ToolRegistry()
    policy = ToolPolicy(
        registry=registry,
        context_validator=MagicMock(),
        pending_confirmations=PendingConfirmationStore(),
    )
    return policy.authorize(LLMToolCall(id="call-1", name=name, arguments=arguments), CONTEXT)


@pytest.mark.parametrize(
    ("name", "arguments", "service_method", "expected_result"),
    [
        (
            "create_transaction",
            {
                "type": "expense",
                "amount": "85.00",
                "description": "Almoço",
                "category": "alimentacao",
                "occurred_at": "2026-08-13T12:00:00-03:00",
            },
            "create_transaction",
            TransactionData(
                transaction_id="transaction-1",
                type="expense",
                amount=Decimal("85.00"),
                description="Almoço",
                category="alimentacao",
                occurred_at=datetime(2026, 8, 13, 15, tzinfo=timezone.utc),
            ),
        ),
        (
            "list_transactions",
            {"start_datetime": "2026-08-01T00:00:00-03:00"},
            "list_transactions",
            TransactionListResult(items=[]),
        ),
        (
            "financial_summary",
            {"start_datetime": "2026-08-01T00:00:00-03:00"},
            "summarize_finances",
            FinancialSummaryResult(
                income_total=Decimal("100.00"),
                expense_total=Decimal("85.00"),
                balance=Decimal("15.00"),
            ),
        ),
    ],
)
async def test_financial_handlers_execute_only_authorized_calls_and_return_json_contracts(
    name: str,
    arguments: dict[str, object],
    service_method: str,
    expected_result: object,
) -> None:
    service = MagicMock(spec=FinancialService)
    getattr(service, service_method).return_value = expected_result
    registry = ToolRegistry()
    executor = ToolExecutor(registry, FinancialToolHandlers(service).handlers())

    result = await executor.execute(create_authorized_decision(name, arguments))

    assert result.status is ToolExecutionStatus.SUCCESS
    assert result.data == expected_result.model_dump(mode="json")
    getattr(service, service_method).assert_called_once()


async def test_financial_handlers_do_not_enable_tools_outside_the_financial_scope() -> None:
    service = MagicMock(spec=FinancialService)
    registry = ToolRegistry()
    executor = ToolExecutor(registry, FinancialToolHandlers(service).handlers())
    decision = create_authorized_decision(
        "create_appointment",
        {"title": "Consulta", "start_datetime": "2026-08-14T09:00:00-03:00"},
    )

    result = await executor.execute(decision)

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "tool_unavailable"
    assert service.method_calls == []


def test_financial_handler_mapping_has_only_the_three_financial_tools() -> None:
    handlers = FinancialToolHandlers(MagicMock(spec=FinancialService)).handlers()

    assert set(handlers) == {"create_transaction", "list_transactions", "financial_summary"}


async def test_financial_storage_failures_are_classified_without_exposing_database_details() -> (
    None
):
    service = MagicMock(spec=FinancialService)
    service.create_transaction.side_effect = RepositoryError("postgresql://app:secret@database")
    logger = MagicMock()
    observability = ToolObservability(logger=logger, metrics=ToolMetrics())
    executor = ToolExecutor(
        ToolRegistry(),
        FinancialToolHandlers(service).handlers(),
        observability=observability,
    )
    decision = create_authorized_decision(
        "create_transaction",
        {
            "type": "expense",
            "amount": "85.00",
            "description": "Almoço privado",
            "category": "alimentacao",
            "occurred_at": "2026-08-13T12:00:00-03:00",
        },
    )

    result = await executor.execute(decision, request_id="request-id")

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "financial_storage_unavailable"
    assert result.failure_classification is ToolFailureClassification.TRANSIENT
    assert "secret" not in str(result.model_dump())
    record = logger.info.call_args.kwargs["extra"]
    assert record["request_id"] == "request-id"
    assert record["tool_name"] == "create_transaction"
    assert record["status"] == "error"
    assert record["failure_classification"] == "transient"
    assert "85.00" not in str(record)
    assert "Almoço privado" not in str(record)


def test_application_dependencies_register_financial_appointment_and_reminder_handlers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://app:password@localhost:5432/test")
    monkeypatch.setattr("app.dependencies.get_llm_provider", MagicMock())

    service = get_assistant_service(MagicMock())

    assert set(service._tool_executor._handlers) == {
        "create_transaction",
        "list_transactions",
        "financial_summary",
        "create_appointment",
        "list_appointments",
        "cancel_appointment",
        "create_reminder",
        "list_reminders",
    }
    get_settings.cache_clear()
