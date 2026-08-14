from datetime import datetime
from unittest.mock import MagicMock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.models import Appointment, AppointmentStatus
from app.services import (
    AppointmentNotCancellableError,
    AppointmentReference,
    AppointmentResolutionStatus,
    AppointmentService,
)
from app.tools.schemas import (
    CancelAppointmentArguments,
    CreateAppointmentArguments,
    ListAppointmentsArguments,
)

TIMEZONE = ZoneInfo("America/Sao_Paulo")
APPOINTMENT_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")


def create_appointment(status: AppointmentStatus = AppointmentStatus.SCHEDULED) -> Appointment:
    return Appointment(
        id=APPOINTMENT_ID,
        user_id=uuid4(),
        title="Dentista",
        start_at=datetime(2026, 8, 20, 15, tzinfo=TIMEZONE),
        status=status,
    )


def test_appointment_service_creates_and_lists_validated_appointments() -> None:
    repository = MagicMock()
    appointment = create_appointment()
    repository.create.return_value = appointment
    repository.list_for_user.return_value = [appointment]
    service = AppointmentService(repository)
    user_id = appointment.user_id
    create_arguments = CreateAppointmentArguments(
        title="Dentista",
        description="Retorno",
        location="Clínica",
        start_datetime="2026-08-20T15:00:00-03:00",
    )

    created = service.create_appointment(user_id, create_arguments)
    listed = service.list_appointments(
        user_id,
        ListAppointmentsArguments(
            start_datetime="2026-08-20T00:00:00-03:00",
            end_datetime="2026-08-21T00:00:00-03:00",
        ),
    )

    assert created.appointment_id == str(APPOINTMENT_ID)
    assert listed.items == [created]
    repository.create.assert_called_once_with(
        user_id=user_id,
        title="Dentista",
        description="Retorno",
        location="Clínica",
        start_at=datetime(2026, 8, 20, 15, tzinfo=TIMEZONE),
        end_at=None,
    )
    repository.commit.assert_called_once_with()
    repository.list_for_user.assert_called_once()


def test_appointment_service_resolves_references_without_cancelling_ambiguous_candidates() -> None:
    repository = MagicMock()
    first = create_appointment()
    second = Appointment(
        id=uuid4(),
        user_id=first.user_id,
        title="Dentista",
        start_at=datetime(2026, 8, 21, 15, tzinfo=TIMEZONE),
        status=AppointmentStatus.SCHEDULED,
    )
    service = AppointmentService(repository)
    reference = AppointmentReference(title="  DENTISTA  ")

    repository.find_scheduled_for_user.return_value = []
    not_found = service.resolve_cancellation_reference(first.user_id, reference)
    repository.find_scheduled_for_user.return_value = [first]
    unique = service.resolve_cancellation_reference(first.user_id, reference)
    repository.find_scheduled_for_user.return_value = [first, second]
    ambiguous = service.resolve_cancellation_reference(first.user_id, reference)

    assert not_found.status is AppointmentResolutionStatus.NOT_FOUND
    assert not_found.appointment_id is None
    assert unique.status is AppointmentResolutionStatus.UNIQUE
    assert unique.appointment_id == first.id
    assert ambiguous.status is AppointmentResolutionStatus.AMBIGUOUS
    assert ambiguous.appointment_id is None
    assert [candidate.appointment_id for candidate in ambiguous.candidates] == [
        str(first.id),
        str(second.id),
    ]
    repository.cancel_for_user.assert_not_called()
    repository.commit.assert_not_called()
    assert repository.find_scheduled_for_user.call_args.kwargs["title"] == "DENTISTA"


def test_appointment_service_cancels_only_a_scheduled_appointment_for_the_requested_user() -> None:
    repository = MagicMock()
    appointment = create_appointment()
    repository.get_for_user.return_value = appointment
    repository.cancel_for_user.return_value = appointment
    service = AppointmentService(repository)

    result = service.cancel_appointment(
        appointment.user_id,
        CancelAppointmentArguments(appointment_id=appointment.id),
    )

    assert result.appointment_id == str(appointment.id)
    repository.cancel_for_user.assert_called_once_with(appointment.id, appointment.user_id)
    repository.commit.assert_called_once_with()


@pytest.mark.parametrize("status", [AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED])
def test_appointment_service_refuses_to_cancel_an_appointment_not_scheduled(
    status: AppointmentStatus,
) -> None:
    repository = MagicMock()
    appointment = create_appointment(status)
    repository.get_for_user.return_value = appointment
    service = AppointmentService(repository)

    with pytest.raises(AppointmentNotCancellableError):
        service.cancel_appointment(
            appointment.user_id,
            CancelAppointmentArguments(appointment_id=appointment.id),
        )

    repository.cancel_for_user.assert_not_called()
    repository.commit.assert_not_called()


@pytest.mark.parametrize(
    "factory",
    [
        lambda: AppointmentReference(title="   "),
        lambda: AppointmentReference(start_datetime="2026-08-20T15:00:00-03:00"),
        lambda: AppointmentReference(title="Dentista", start_datetime="2026-08-20T15:00:00"),
        lambda: AppointmentReference(
            title="Dentista",
            start_datetime="2026-08-20T15:00:00-03:00",
            end_datetime="2026-08-20T15:00:00-03:00",
        ),
    ],
)
def test_appointment_reference_requires_a_safe_title_and_complete_absolute_interval(
    factory: object,
) -> None:
    with pytest.raises(ValidationError):
        factory()
