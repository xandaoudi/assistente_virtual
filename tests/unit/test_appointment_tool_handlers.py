from datetime import datetime
from unittest.mock import MagicMock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from app.llm.base import LLMToolCall
from app.repositories import RepositoryError
from app.services import AppointmentNotCancellableError, AppointmentService
from app.tools.appointments import AppointmentToolHandlers
from app.tools.executor import ToolExecutionStatus, ToolExecutor, ToolFailureClassification
from app.tools.policy import PendingConfirmationStore, ToolCallContext, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.schemas import AppointmentData, AppointmentListResult

CONTEXT = ToolCallContext(user_id=uuid4(), conversation_id=uuid4())
APPOINTMENT_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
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
            "create_appointment",
            {"title": "Consulta", "start_datetime": "2026-08-20T15:00:00-03:00"},
            "create_appointment",
            AppointmentData(
                appointment_id=str(APPOINTMENT_ID),
                title="Consulta",
                start_datetime=datetime(2026, 8, 20, 15, tzinfo=TIMEZONE),
            ),
        ),
        (
            "list_appointments",
            {"start_datetime": "2026-08-20T00:00:00-03:00"},
            "list_appointments",
            AppointmentListResult(items=[]),
        ),
        (
            "cancel_appointment",
            {"appointment_id": str(APPOINTMENT_ID)},
            "cancel_appointment",
            AppointmentData(
                appointment_id=str(APPOINTMENT_ID),
                title="Consulta",
                start_datetime=datetime(2026, 8, 20, 15, tzinfo=TIMEZONE),
            ),
        ),
    ],
)
async def test_appointment_handlers_execute_authorized_calls_and_return_json_contracts(
    name: str,
    arguments: dict[str, object],
    service_method: str,
    expected_result: object,
) -> None:
    service = MagicMock(spec=AppointmentService)
    getattr(service, service_method).return_value = expected_result
    executor = ToolExecutor(ToolRegistry(), AppointmentToolHandlers(service).handlers())

    result = await executor.execute(create_authorized_decision(name, arguments))

    assert result.status is ToolExecutionStatus.SUCCESS
    assert result.data == expected_result.model_dump(mode="json")
    getattr(service, service_method).assert_called_once()


async def test_appointment_handlers_keep_reminder_and_bill_tools_unavailable() -> None:
    service = MagicMock(spec=AppointmentService)
    executor = ToolExecutor(ToolRegistry(), AppointmentToolHandlers(service).handlers())
    decision = create_authorized_decision(
        "create_reminder",
        {"title": "Pagar conta", "scheduled_at": "2026-08-20T15:00:00-03:00"},
    )

    result = await executor.execute(decision)

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "tool_unavailable"
    assert service.method_calls == []


def test_appointment_handler_mapping_has_only_the_three_appointment_tools() -> None:
    handlers = AppointmentToolHandlers(MagicMock(spec=AppointmentService)).handlers()

    assert set(handlers) == {"create_appointment", "list_appointments", "cancel_appointment"}


@pytest.mark.parametrize(
    ("service_error", "expected_code", "expected_classification"),
    [
        (
            RepositoryError("postgresql://app:secret@database"),
            "appointment_storage_unavailable",
            "transient",
        ),
        (AppointmentNotCancellableError("privado"), "appointment_not_cancellable", "permanent"),
    ],
)
async def test_appointment_handler_failures_are_classified_without_exposing_details(
    service_error: Exception,
    expected_code: str,
    expected_classification: str,
) -> None:
    service = MagicMock(spec=AppointmentService)
    service.cancel_appointment.side_effect = service_error
    executor = ToolExecutor(ToolRegistry(), AppointmentToolHandlers(service).handlers())

    result = await executor.execute(
        create_authorized_decision("cancel_appointment", {"appointment_id": str(APPOINTMENT_ID)})
    )

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == expected_code
    assert result.failure_classification is ToolFailureClassification(expected_classification)
    assert "secret" not in str(result.model_dump())
    assert "privado" not in str(result.model_dump())
