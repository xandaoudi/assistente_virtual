from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import Field, model_validator

from app.models import Appointment, AppointmentStatus
from app.repositories import AppointmentNotFoundError, AppointmentRepository
from app.tools.schemas import (
    AppointmentData,
    AppointmentListResult,
    AppointmentSchema,
    CancelAppointmentArguments,
    CreateAppointmentArguments,
    ListAppointmentsArguments,
)


class AppointmentReference(AppointmentSchema):
    title: str = Field(min_length=1, max_length=255)
    start_datetime: datetime | None = None
    end_datetime: datetime | None = None

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "AppointmentReference":
        if (self.start_datetime is None) != (self.end_datetime is None):
            raise ValueError("O intervalo de referência deve possuir início e fim.")
        if self.end_datetime is not None and self.end_datetime <= self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class AppointmentResolutionStatus(StrEnum):
    NOT_FOUND = "not_found"
    UNIQUE = "unique"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class AppointmentReferenceResolution:
    status: AppointmentResolutionStatus
    candidates: tuple[AppointmentData, ...]
    appointment_id: UUID | None = None


class AppointmentNotCancellableError(ValueError):
    pass


class AppointmentService:
    def __init__(self, appointment_repository: AppointmentRepository) -> None:
        self._appointment_repository = appointment_repository

    def create_appointment(
        self,
        user_id: UUID,
        arguments: CreateAppointmentArguments,
    ) -> AppointmentData:
        appointment = self._appointment_repository.create(
            user_id=user_id,
            title=arguments.title,
            description=arguments.description,
            location=arguments.location,
            start_at=arguments.start_datetime,
            end_at=arguments.end_datetime,
        )
        self._appointment_repository.commit()
        return _to_appointment_data(appointment)

    def list_appointments(
        self,
        user_id: UUID,
        arguments: ListAppointmentsArguments,
    ) -> AppointmentListResult:
        appointments = self._appointment_repository.list_for_user(
            user_id=user_id,
            start_at=arguments.start_datetime,
            end_at=arguments.end_datetime,
        )
        return AppointmentListResult(
            items=[_to_appointment_data(appointment) for appointment in appointments]
        )

    def resolve_cancellation_reference(
        self,
        user_id: UUID,
        reference: AppointmentReference,
    ) -> AppointmentReferenceResolution:
        appointments = self._appointment_repository.find_scheduled_for_user(
            user_id=user_id,
            title=reference.title,
            start_at=reference.start_datetime,
            end_at=reference.end_datetime,
        )
        candidates = tuple(_to_appointment_data(appointment) for appointment in appointments)
        if not candidates:
            return AppointmentReferenceResolution(AppointmentResolutionStatus.NOT_FOUND, candidates)
        if len(candidates) == 1:
            return AppointmentReferenceResolution(
                AppointmentResolutionStatus.UNIQUE,
                candidates,
                appointments[0].id,
            )
        return AppointmentReferenceResolution(AppointmentResolutionStatus.AMBIGUOUS, candidates)

    def resolve_cancellation(
        self,
        user_id: UUID,
        arguments: CancelAppointmentArguments,
    ) -> AppointmentReferenceResolution:
        if arguments.appointment_id is None:
            return self.resolve_cancellation_reference(
                user_id,
                AppointmentReference(
                    title=arguments.reference_title,
                    start_datetime=arguments.start_datetime,
                    end_datetime=arguments.end_datetime,
                ),
            )
        try:
            appointment = self._appointment_repository.get_for_user(
                arguments.appointment_id, user_id
            )
        except AppointmentNotFoundError:
            return AppointmentReferenceResolution(AppointmentResolutionStatus.NOT_FOUND, ())
        if appointment.status is not AppointmentStatus.SCHEDULED:
            return AppointmentReferenceResolution(AppointmentResolutionStatus.NOT_FOUND, ())
        return AppointmentReferenceResolution(
            AppointmentResolutionStatus.UNIQUE,
            (_to_appointment_data(appointment),),
            appointment.id,
        )

    def cancel_appointment(
        self,
        user_id: UUID,
        arguments: CancelAppointmentArguments,
    ) -> AppointmentData:
        appointment = self._appointment_repository.get_for_user(arguments.appointment_id, user_id)
        if appointment.status is not AppointmentStatus.SCHEDULED:
            raise AppointmentNotCancellableError("O compromisso não pode ser cancelado.")
        cancelled = self._appointment_repository.cancel_for_user(arguments.appointment_id, user_id)
        self._appointment_repository.commit()
        return _to_appointment_data(cancelled)


def _to_appointment_data(appointment: Appointment) -> AppointmentData:
    return AppointmentData(
        appointment_id=str(appointment.id),
        title=appointment.title,
        start_datetime=appointment.start_at,
    )
