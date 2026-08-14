from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models import Appointment, AppointmentStatus
from app.repositories import (
    AppointmentAlreadyCancelledError,
    AppointmentNotFoundError,
    AppointmentRepository,
)

START_AT = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
END_AT = datetime(2026, 8, 20, 13, tzinfo=timezone.utc)


def test_appointment_repository_creates_an_appointment_for_the_requested_user() -> None:
    session = MagicMock()
    user_id = uuid4()

    appointment = AppointmentRepository(session).create(
        user_id=user_id,
        title="Consulta",
        description="Retorno anual",
        location="Clínica",
        start_at=START_AT,
        end_at=END_AT,
    )

    assert appointment.user_id == user_id
    assert appointment.title == "Consulta"
    assert appointment.status is AppointmentStatus.SCHEDULED
    session.add.assert_called_once_with(appointment)
    session.flush.assert_called_once_with()


def test_appointment_repository_lists_only_scheduled_items_in_a_stable_order() -> None:
    session = MagicMock()
    records = MagicMock()
    records.all.return_value = []
    session.scalars.return_value = records

    result = AppointmentRepository(session).list_for_user(uuid4(), START_AT, END_AT)

    assert result == []
    statement = session.scalars.call_args.args[0]
    rendered_statement = str(statement)
    assert "appointments.user_id" in rendered_statement
    assert "appointments.status" in rendered_statement
    assert "appointments.start_at >=" in rendered_statement
    assert "appointments.start_at <=" in rendered_statement
    assert "ORDER BY appointments.start_at ASC, appointments.id ASC" in rendered_statement


def test_appointment_repository_gets_and_cancels_only_the_requested_user_appointment() -> None:
    session = MagicMock()
    appointment = Appointment(
        id=uuid4(),
        user_id=uuid4(),
        title="Consulta",
        start_at=START_AT,
    )
    session.scalars.return_value.one_or_none.return_value = appointment
    repository = AppointmentRepository(session)

    result = repository.cancel_for_user(appointment.id, appointment.user_id)

    assert result is appointment
    assert appointment.status is AppointmentStatus.CANCELLED
    session.flush.assert_called_once_with()
    statement = session.scalars.call_args.args[0]
    assert "appointments.id" in str(statement)
    assert "appointments.user_id" in str(statement)


def test_appointment_repository_rejects_missing_and_already_cancelled_appointments() -> None:
    session = MagicMock()
    session.scalars.return_value.one_or_none.return_value = None
    repository = AppointmentRepository(session)

    with pytest.raises(AppointmentNotFoundError):
        repository.cancel_for_user(uuid4(), uuid4())

    appointment = Appointment(
        id=uuid4(),
        user_id=uuid4(),
        title="Consulta",
        start_at=START_AT,
        status=AppointmentStatus.CANCELLED,
    )
    session.scalars.return_value.one_or_none.return_value = appointment

    with pytest.raises(AppointmentAlreadyCancelledError):
        repository.cancel_for_user(appointment.id, appointment.user_id)
    session.flush.assert_not_called()


@pytest.mark.parametrize(
    ("start_at", "end_at"),
    [
        (datetime(2026, 8, 20, 9), None),
        (START_AT, datetime(2026, 8, 20, 10)),
        (END_AT, START_AT),
    ],
)
def test_appointment_repository_rejects_invalid_temporal_values(
    start_at: datetime,
    end_at: datetime | None,
) -> None:
    repository = AppointmentRepository(MagicMock())

    with pytest.raises(ValueError):
        repository.list_for_user(uuid4(), start_at, end_at)
