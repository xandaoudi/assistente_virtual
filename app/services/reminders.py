from __future__ import annotations

from uuid import UUID

from app.models import Reminder
from app.repositories import ReminderRepository
from app.tools.schemas import (
    CreateReminderArguments,
    ListRemindersArguments,
    ReminderData,
    ReminderListResult,
)


class ReminderService:
    def __init__(self, reminder_repository: ReminderRepository) -> None:
        self._reminder_repository = reminder_repository

    def create_reminder(
        self,
        user_id: UUID,
        arguments: CreateReminderArguments,
    ) -> ReminderData:
        reminder = self._reminder_repository.create(
            user_id=user_id,
            title=arguments.title,
            description=arguments.description,
            scheduled_at=arguments.scheduled_at,
        )
        self._reminder_repository.commit()
        return _to_reminder_data(reminder)

    def list_reminders(
        self,
        user_id: UUID,
        arguments: ListRemindersArguments,
    ) -> ReminderListResult:
        reminders = self._reminder_repository.list_for_user(
            user_id=user_id,
            start_at=arguments.start_datetime,
            end_at=arguments.end_datetime,
        )
        return ReminderListResult(items=[_to_reminder_data(reminder) for reminder in reminders])


def _to_reminder_data(reminder: Reminder) -> ReminderData:
    return ReminderData(
        reminder_id=str(reminder.id),
        title=reminder.title,
        scheduled_at=reminder.scheduled_at,
        status=reminder.status.value,
    )
