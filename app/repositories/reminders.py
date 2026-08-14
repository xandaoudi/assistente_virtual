from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Reminder, ReminderStatus
from app.repositories.base import Repository, RepositoryError


class ReminderNotFoundError(RepositoryError):
    pass


class ReminderNotPendingError(RepositoryError):
    pass


class ReminderRepository(Repository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create(
        self,
        user_id: UUID,
        title: str,
        description: str | None,
        scheduled_at: datetime,
    ) -> Reminder:
        _validate_aware_datetime(scheduled_at, "A data de agendamento")
        reminder = Reminder(
            user_id=user_id,
            title=title,
            description=description,
            scheduled_at=scheduled_at,
            status=ReminderStatus.PENDING,
        )
        self._session.add(reminder)
        self._session.flush()
        return reminder

    def list_for_user(
        self,
        user_id: UUID,
        start_at: datetime,
        end_at: datetime | None = None,
        status: ReminderStatus | None = None,
    ) -> list[Reminder]:
        _validate_datetime_range(start_at, end_at)
        filters: list[object] = [
            Reminder.user_id == user_id,
            Reminder.scheduled_at >= start_at,
        ]
        if end_at is not None:
            filters.append(Reminder.scheduled_at <= end_at)
        if status is not None:
            filters.append(Reminder.status == status)
        statement = (
            select(Reminder)
            .where(*filters)
            .order_by(Reminder.scheduled_at.asc(), Reminder.id.asc())
        )
        return list(self._session.scalars(statement).all())

    def get_for_user(self, reminder_id: UUID, user_id: UUID) -> Reminder:
        statement = select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.user_id == user_id,
        )
        reminder = self._session.scalars(statement).one_or_none()
        if reminder is None:
            raise ReminderNotFoundError("O lembrete não foi encontrado.")
        return reminder

    def list_due_pending(self, current_time: datetime) -> list[Reminder]:
        _validate_aware_datetime(current_time, "A data de referência")
        statement = (
            select(Reminder)
            .where(
                Reminder.status == ReminderStatus.PENDING,
                Reminder.scheduled_at <= current_time,
            )
            .order_by(Reminder.scheduled_at.asc(), Reminder.id.asc())
        )
        return list(self._session.scalars(statement).all())

    def list_due_pending_for_processing(self, current_time: datetime) -> list[Reminder]:
        _validate_aware_datetime(current_time, "A data de referência")
        statement = (
            select(Reminder)
            .where(
                Reminder.status == ReminderStatus.PENDING,
                Reminder.scheduled_at <= current_time,
            )
            .order_by(Reminder.scheduled_at.asc(), Reminder.id.asc())
            .with_for_update(skip_locked=True)
        )
        return list(self._session.scalars(statement).all())

    def mark_as_sent_for_user(
        self,
        reminder_id: UUID,
        user_id: UUID,
        sent_at: datetime,
    ) -> Reminder:
        _validate_aware_datetime(sent_at, "A data de envio")
        statement = (
            update(Reminder)
            .where(
                Reminder.id == reminder_id,
                Reminder.user_id == user_id,
                Reminder.status == ReminderStatus.PENDING,
            )
            .values(status=ReminderStatus.SENT, sent_at=sent_at)
            .returning(Reminder)
        )
        reminder = self._session.execute(statement).scalar_one_or_none()
        if reminder is not None:
            return reminder

        self.get_for_user(reminder_id, user_id)
        raise ReminderNotPendingError("O lembrete não está pendente.")


def _validate_datetime_range(start_at: datetime, end_at: datetime | None) -> None:
    _validate_aware_datetime(start_at, "A data inicial")
    if end_at is not None:
        _validate_aware_datetime(end_at, "A data final")
        if end_at <= start_at:
            raise ValueError("A data final deve ser posterior à data inicial.")


def _validate_aware_datetime(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} deve incluir timezone.")
