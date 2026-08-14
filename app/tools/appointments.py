from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from app.repositories import RepositoryError
from app.services import AppointmentNotCancellableError, AppointmentService
from app.tools.executor import ToolPermanentError, ToolTransientError
from app.tools.policy import ValidatedToolCall
from app.tools.schemas import (
    CancelAppointmentArguments,
    CreateAppointmentArguments,
    ListAppointmentsArguments,
)

AppointmentToolHandler = Callable[[ValidatedToolCall], BaseModel]


class AppointmentToolHandlers:
    def __init__(self, appointment_service: AppointmentService) -> None:
        self._appointment_service = appointment_service

    def handlers(self) -> dict[str, AppointmentToolHandler]:
        return {
            "create_appointment": self.create_appointment,
            "list_appointments": self.list_appointments,
            "cancel_appointment": self.cancel_appointment,
        }

    def create_appointment(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, CreateAppointmentArguments)
        try:
            return self._appointment_service.create_appointment(
                tool_call.context.user_id, arguments
            )
        except RepositoryError:
            raise ToolTransientError("appointment_storage_unavailable") from None

    def list_appointments(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, ListAppointmentsArguments)
        try:
            return self._appointment_service.list_appointments(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("appointment_storage_unavailable") from None

    def cancel_appointment(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, CancelAppointmentArguments)
        if arguments.appointment_id is None:
            raise ToolPermanentError("appointment_identification_required")
        try:
            return self._appointment_service.cancel_appointment(
                tool_call.context.user_id, arguments
            )
        except AppointmentNotCancellableError:
            raise ToolPermanentError("appointment_not_cancellable") from None
        except RepositoryError:
            raise ToolTransientError("appointment_storage_unavailable") from None


def _validated_arguments[T: BaseModel](
    tool_call: ValidatedToolCall,
    expected_type: type[T],
) -> T:
    if not isinstance(tool_call.arguments, expected_type):
        raise ToolPermanentError("invalid_appointment_arguments")
    return tool_call.arguments
