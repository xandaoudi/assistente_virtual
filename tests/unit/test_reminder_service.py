from datetime import datetime
from unittest.mock import MagicMock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from app.models import Reminder, ReminderStatus
from app.services import ReminderService
from app.tools.schemas import CreateReminderArguments, ListRemindersArguments

TIMEZONE = ZoneInfo("America/Sao_Paulo")
REMINDER_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")


def create_reminder() -> Reminder:
    return Reminder(
        id=REMINDER_ID,
        user_id=uuid4(),
        title="Ligar para João",
        description="Confirmar consulta",
        scheduled_at=datetime(2026, 8, 20, 8, tzinfo=TIMEZONE),
        status=ReminderStatus.PENDING,
    )


def test_reminder_service_creates_and_lists_serializable_reminders() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.create.return_value = reminder
    repository.list_for_user.return_value = [reminder]
    service = ReminderService(repository)
    create_arguments = CreateReminderArguments(
        title="Ligar para João",
        description="Confirmar consulta",
        scheduled_at="2026-08-20T08:00:00-03:00",
    )

    created = service.create_reminder(reminder.user_id, create_arguments)
    listed = service.list_reminders(
        reminder.user_id,
        ListRemindersArguments(
            start_datetime="2026-08-20T00:00:00-03:00",
            end_datetime="2026-08-21T00:00:00-03:00",
        ),
    )

    assert created.reminder_id == str(REMINDER_ID)
    assert created.status == "pending"
    assert listed.items == [created]
    repository.create.assert_called_once_with(
        user_id=reminder.user_id,
        title="Ligar para João",
        description="Confirmar consulta",
        scheduled_at=datetime(2026, 8, 20, 8, tzinfo=TIMEZONE),
    )
    repository.commit.assert_called_once_with()
    repository.list_for_user.assert_called_once_with(
        user_id=reminder.user_id,
        start_at=datetime(2026, 8, 20, 0, tzinfo=TIMEZONE),
        end_at=datetime(2026, 8, 21, 0, tzinfo=TIMEZONE),
    )
