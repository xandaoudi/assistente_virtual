from datetime import datetime
from unittest.mock import MagicMock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from app.llm.base import LLMToolCall
from app.repositories import RepositoryError
from app.services import ReminderService
from app.tools.executor import ToolExecutionStatus, ToolExecutor, ToolFailureClassification
from app.tools.policy import PendingConfirmationStore, ToolCallContext, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.reminders import ReminderToolHandlers
from app.tools.schemas import ReminderData, ReminderListResult

CONTEXT = ToolCallContext(user_id=uuid4(), conversation_id=uuid4())
REMINDER_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
TIMEZONE = ZoneInfo("America/Sao_Paulo")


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
            "create_reminder",
            {"title": "Ligar para João", "scheduled_at": "2026-08-20T08:00:00-03:00"},
            "create_reminder",
            ReminderData(
                reminder_id=str(REMINDER_ID),
                title="Ligar para João",
                scheduled_at=datetime(2026, 8, 20, 8, tzinfo=TIMEZONE),
                status="pending",
            ),
        ),
        (
            "list_reminders",
            {"start_datetime": "2026-08-20T00:00:00-03:00"},
            "list_reminders",
            ReminderListResult(items=[]),
        ),
    ],
)
async def test_reminder_handlers_execute_authorized_calls_and_return_json_contracts(
    name: str,
    arguments: dict[str, object],
    service_method: str,
    expected_result: object,
) -> None:
    service = MagicMock(spec=ReminderService)
    getattr(service, service_method).return_value = expected_result
    executor = ToolExecutor(ToolRegistry(), ReminderToolHandlers(service).handlers())

    result = await executor.execute(create_authorized_decision(name, arguments))

    assert result.status is ToolExecutionStatus.SUCCESS
    assert result.data == expected_result.model_dump(mode="json")
    getattr(service, service_method).assert_called_once()


async def test_reminder_handlers_keep_cancel_reminder_unavailable() -> None:
    service = MagicMock(spec=ReminderService)
    executor = ToolExecutor(ToolRegistry(), ReminderToolHandlers(service).handlers())
    decision = create_authorized_decision("cancel_reminder", {"reminder_id": str(REMINDER_ID)})

    result = await executor.execute(decision)

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "tool_unavailable"
    assert service.method_calls == []


def test_reminder_handler_mapping_has_only_the_two_authorized_reminder_tools() -> None:
    handlers = ReminderToolHandlers(MagicMock(spec=ReminderService)).handlers()

    assert set(handlers) == {"create_reminder", "list_reminders"}


@pytest.mark.parametrize("service_method", ["create_reminder", "list_reminders"])
async def test_reminder_handler_storage_failures_are_sanitized(service_method: str) -> None:
    service = MagicMock(spec=ReminderService)
    getattr(service, service_method).side_effect = RepositoryError("postgresql://app:secret@database")
    executor = ToolExecutor(ToolRegistry(), ReminderToolHandlers(service).handlers())
    calls = {
        "create_reminder": (
            "create_reminder",
            {"title": "Ligar para João", "scheduled_at": "2026-08-20T08:00:00-03:00"},
        ),
        "list_reminders": ("list_reminders", {"start_datetime": "2026-08-20T00:00:00-03:00"}),
    }
    name, arguments = calls[service_method]

    result = await executor.execute(create_authorized_decision(name, arguments))

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "reminder_storage_unavailable"
    assert result.failure_classification is ToolFailureClassification.TRANSIENT
    assert "secret" not in str(result.model_dump())
