from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Appointment, AppointmentStatus
from app.repositories.base import Repository, RepositoryError


class AppointmentNotFoundError(RepositoryError):
    pass


class AppointmentAlreadyCancelledError(RepositoryError):
    pass


class AppointmentRepository(Repository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create(
        self,
        user_id: UUID,
        title: str,
        description: str | None,
        location: str | None,
        start_at: datetime,
        end_at: datetime | None,
    ) -> Appointment:
        _validate_datetime_range(start_at, end_at)
        appointment = Appointment(
            user_id=user_id,
            title=title,
            description=description,
            location=location,
            start_at=start_at,
            end_at=end_at,
            status=AppointmentStatus.SCHEDULED,
        )
        self._session.add(appointment)
        self._session.flush()
        return appointment

    def list_for_user(
        self,
        user_id: UUID,
        start_at: datetime,
        end_at: datetime | None = None,
    ) -> list[Appointment]:
        _validate_datetime_range(start_at, end_at)
        filters: list[object] = [
            Appointment.user_id == user_id,
            Appointment.status == AppointmentStatus.SCHEDULED,
            Appointment.start_at >= start_at,
        ]
        if end_at is not None:
            filters.append(Appointment.start_at <= end_at)
        statement = (
            select(Appointment)
            .where(*filters)
            .order_by(Appointment.start_at.asc(), Appointment.id.asc())
        )
        return list(self._session.scalars(statement).all())

    def get_for_user(self, appointment_id: UUID, user_id: UUID) -> Appointment:
        statement = select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.user_id == user_id,
        )
        appointment = self._session.scalars(statement).one_or_none()
        if appointment is None:
            raise AppointmentNotFoundError("O compromisso não foi encontrado.")
        return appointment

    def find_scheduled_for_user(
        self,
        user_id: UUID,
        title: str,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> list[Appointment]:
        _validate_optional_datetime_range(start_at, end_at)
        filters: list[object] = [
            Appointment.user_id == user_id,
            Appointment.status == AppointmentStatus.SCHEDULED,
            func.lower(Appointment.title) == title.casefold(),
        ]
        if start_at is not None:
            filters.append(Appointment.start_at >= start_at)
            filters.append(Appointment.start_at <= end_at)
        statement = (
            select(Appointment)
            .where(*filters)
            .order_by(Appointment.start_at.asc(), Appointment.id.asc())
        )
        return list(self._session.scalars(statement).all())

    def cancel_for_user(self, appointment_id: UUID, user_id: UUID) -> Appointment:
        appointment = self.get_for_user(appointment_id, user_id)
        if appointment.status is AppointmentStatus.CANCELLED:
            raise AppointmentAlreadyCancelledError("O compromisso já está cancelado.")
        appointment.status = AppointmentStatus.CANCELLED
        self._session.flush()
        return appointment


def _validate_datetime_range(start_at: datetime, end_at: datetime | None) -> None:
    if start_at.tzinfo is None or start_at.utcoffset() is None:
        raise ValueError("A data inicial deve incluir timezone.")
    if end_at is not None and (end_at.tzinfo is None or end_at.utcoffset() is None):
        raise ValueError("A data final deve incluir timezone.")
    if end_at is not None and end_at <= start_at:
        raise ValueError("A data final deve ser posterior à data inicial.")


def _validate_optional_datetime_range(start_at: datetime | None, end_at: datetime | None) -> None:
    if (start_at is None) != (end_at is None):
        raise ValueError("O intervalo de referência deve possuir início e fim.")
    if start_at is not None:
        _validate_datetime_range(start_at, end_at)
