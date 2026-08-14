from datetime import datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.tools.registry import ToolRegistry
from app.tools.schemas import (
    REMINDER_TIMEZONE,
    CreateReminderArguments,
    DueReminder,
    ListRemindersArguments,
    ReminderData,
    ReminderNotification,
)


def test_create_reminder_contract_normalizes_values_to_the_domain_timezone() -> None:
    arguments = CreateReminderArguments(
        title="  Ligar para João  ",
        description="  Confirmar a consulta  ",
        scheduled_at=datetime(2026, 8, 20, 11, tzinfo=timezone.utc),
    )

    assert arguments.title == "Ligar para João"
    assert arguments.description == "Confirmar a consulta"
    assert arguments.scheduled_at == datetime(2026, 8, 20, 8, tzinfo=REMINDER_TIMEZONE)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CreateReminderArguments(title="   ", scheduled_at="2026-08-20T08:00:00-03:00"),
        lambda: CreateReminderArguments(
            title="Ligar", description="   ", scheduled_at="2026-08-20T08:00:00-03:00"
        ),
        lambda: CreateReminderArguments(title="Ligar", scheduled_at="2026-08-20T08:00:00"),
        lambda: CreateReminderArguments(title="Ligar", scheduled_at="amanhã às 8h"),
    ],
)
def test_create_reminder_contract_rejects_invalid_values(factory: object) -> None:
    with pytest.raises(ValidationError):
        factory()


def test_list_reminders_contract_requires_an_aware_ordered_range() -> None:
    arguments = ListRemindersArguments(
        start_datetime="2026-08-20T11:00:00Z",
        end_datetime="2026-08-27T11:00:00Z",
    )

    assert arguments.start_datetime.tzinfo == ZoneInfo("America/Sao_Paulo")
    assert arguments.end_datetime.tzinfo == ZoneInfo("America/Sao_Paulo")

    with pytest.raises(ValidationError):
        ListRemindersArguments(start_datetime="2026-08-20T08:00:00")
    with pytest.raises(ValidationError):
        ListRemindersArguments(
            start_datetime="2026-08-20T08:00:00-03:00",
            end_datetime="2026-08-20T08:00:00-03:00",
        )


def test_reminder_result_allows_only_persistible_statuses_and_serializes_safely() -> None:
    reminder = ReminderData(
        reminder_id="  reminder-1  ",
        title="  Pagar cartão  ",
        scheduled_at="2026-08-20T11:00:00Z",
        status="pending",
    )

    assert reminder.model_dump(mode="json") == {
        "reminder_id": "reminder-1",
        "title": "Pagar cartão",
        "scheduled_at": "2026-08-20T08:00:00-03:00",
        "status": "pending",
    }
    with pytest.raises(ValidationError):
        ReminderData(
            reminder_id="reminder-1",
            title="Pagar cartão",
            scheduled_at="2026-08-20T08:00:00-03:00",
            status="delivered",
        )


def test_due_reminder_and_notification_contracts_are_provider_neutral() -> None:
    due_reminder = DueReminder(
        reminder_id="bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
        user_id="da2e0391-c6cd-4e1d-a903-f6a008f22d49",
        title="  Ligar para João  ",
        scheduled_at="2026-08-20T11:00:00Z",
        status="pending",
    )
    notification = ReminderNotification(
        reminder_id=due_reminder.reminder_id,
        user_id=due_reminder.user_id,
        content="  Lembrete: ligar para João.  ",
    )

    assert due_reminder.reminder_id == UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
    assert due_reminder.scheduled_at.tzinfo == REMINDER_TIMEZONE
    assert notification.model_dump(mode="json") == {
        "reminder_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
        "user_id": "da2e0391-c6cd-4e1d-a903-f6a008f22d49",
        "content": "Lembrete: ligar para João.",
    }
    assert "telegram" not in notification.model_json_schema()


def test_registry_uses_provider_neutral_reminder_contracts() -> None:
    registry = ToolRegistry()

    assert registry.get("create_reminder").arguments_model is CreateReminderArguments
    assert registry.get("list_reminders").arguments_model is ListRemindersArguments
