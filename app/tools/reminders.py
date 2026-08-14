from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from app.repositories import RepositoryError
from app.services import ReminderService
from app.tools.executor import ToolPermanentError, ToolTransientError
from app.tools.policy import ValidatedToolCall
from app.tools.schemas import CreateReminderArguments, ListRemindersArguments

ReminderToolHandler = Callable[[ValidatedToolCall], BaseModel]


class ReminderToolHandlers:
    def __init__(self, reminder_service: ReminderService) -> None:
        self._reminder_service = reminder_service

    def handlers(self) -> dict[str, ReminderToolHandler]:
        return {
            "create_reminder": self.create_reminder,
            "list_reminders": self.list_reminders,
        }

    def create_reminder(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, CreateReminderArguments)
        try:
            return self._reminder_service.create_reminder(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("reminder_storage_unavailable") from None

    def list_reminders(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, ListRemindersArguments)
        try:
            return self._reminder_service.list_reminders(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("reminder_storage_unavailable") from None


def _validated_arguments[T: BaseModel](
    tool_call: ValidatedToolCall,
    expected_type: type[T],
) -> T:
    if not isinstance(tool_call.arguments, expected_type):
        raise ToolPermanentError("invalid_reminder_arguments")
    return tool_call.arguments
