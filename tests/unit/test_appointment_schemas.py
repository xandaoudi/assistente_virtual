from datetime import datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.tools.registry import ToolRegistry
from app.tools.schemas import (
    APPOINTMENT_TIMEZONE,
    AppointmentData,
    CancelAppointmentArguments,
    CreateAppointmentArguments,
    ListAppointmentsArguments,
)


def test_create_appointment_contract_normalizes_allowed_values_to_the_domain_timezone() -> None:
    arguments = CreateAppointmentArguments(
        title="  Consulta odontológica  ",
        description="  Revisão semestral  ",
        location="  Clínica central  ",
        start_datetime=datetime(2026, 8, 20, 18, tzinfo=timezone.utc),
        end_datetime=datetime(2026, 8, 20, 19, tzinfo=timezone.utc),
    )

    assert arguments.title == "Consulta odontológica"
    assert arguments.description == "Revisão semestral"
    assert arguments.location == "Clínica central"
    assert arguments.start_datetime == datetime(2026, 8, 20, 15, tzinfo=APPOINTMENT_TIMEZONE)
    assert arguments.end_datetime == datetime(2026, 8, 20, 16, tzinfo=APPOINTMENT_TIMEZONE)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CreateAppointmentArguments(title="   ", start_datetime="2026-08-20T15:00:00-03:00"),
        lambda: CreateAppointmentArguments(
            title="Consulta", description="   ", start_datetime="2026-08-20T15:00:00-03:00"
        ),
        lambda: CreateAppointmentArguments(
            title="Consulta", location="   ", start_datetime="2026-08-20T15:00:00-03:00"
        ),
        lambda: CreateAppointmentArguments(
            title="Consulta", start_datetime=datetime(2026, 8, 20, 15, 0)
        ),
        lambda: CreateAppointmentArguments(
            title="Consulta",
            start_datetime="2026-08-20T15:00:00-03:00",
            end_datetime="2026-08-20T15:00:00-03:00",
        ),
        lambda: CreateAppointmentArguments(
            title="Consulta",
            start_datetime="2026-08-20T16:00:00-03:00",
            end_datetime="2026-08-20T15:00:00-03:00",
        ),
        lambda: CreateAppointmentArguments(title="Consulta", start_datetime="amanhã às 15h"),
    ],
)
def test_create_appointment_contract_rejects_invalid_values(factory: object) -> None:
    with pytest.raises(ValidationError):
        factory()


def test_list_appointments_contract_requires_an_aware_ordered_range() -> None:
    arguments = ListAppointmentsArguments(
        start_datetime="2026-08-20T18:00:00Z",
        end_datetime="2026-08-27T18:00:00Z",
    )

    assert arguments.start_datetime.tzinfo == ZoneInfo("America/Sao_Paulo")
    assert arguments.end_datetime.tzinfo == ZoneInfo("America/Sao_Paulo")

    with pytest.raises(ValidationError):
        ListAppointmentsArguments(start_datetime="2026-08-20T15:00:00")
    with pytest.raises(ValidationError):
        ListAppointmentsArguments(
            start_datetime="2026-08-20T15:00:00-03:00",
            end_datetime="2026-08-20T15:00:00-03:00",
        )


def test_appointment_result_and_cancellation_contracts_allow_only_safe_fields() -> None:
    appointment = AppointmentData(
        appointment_id="  appointment-1  ",
        title="  Consulta  ",
        start_datetime="2026-08-20T18:00:00Z",
    )
    cancellation = CancelAppointmentArguments(appointment_id="bb77cff2-579f-4e1b-b16e-a1688c9c4cac")

    assert appointment.model_dump(mode="json") == {
        "appointment_id": "appointment-1",
        "title": "Consulta",
        "start_datetime": "2026-08-20T15:00:00-03:00",
    }
    assert cancellation.appointment_id == UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")

    with pytest.raises(ValidationError):
        CancelAppointmentArguments(appointment_id="appointment-1")
    with pytest.raises(ValidationError):
        AppointmentData(
            appointment_id="appointment-1",
            title="Consulta",
            start_datetime="2026-08-20T15:00:00-03:00",
            description="Conteúdo não permitido",
        )


def test_cancellation_contract_accepts_an_internal_id_or_an_absolute_reference() -> None:
    by_id = CancelAppointmentArguments(appointment_id="bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
    by_reference = CancelAppointmentArguments(
        reference_title="  Dentista  ",
        start_datetime="2026-08-20T00:00:00-03:00",
        end_datetime="2026-08-20T23:59:00-03:00",
    )

    assert by_id.appointment_id == UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
    assert by_reference.reference_title == "Dentista"
    assert by_reference.start_datetime.tzinfo == APPOINTMENT_TIMEZONE
    with pytest.raises(ValidationError):
        CancelAppointmentArguments(
            reference_title="Dentista", start_datetime="2026-08-20T00:00:00-03:00"
        )
    with pytest.raises(ValidationError):
        CancelAppointmentArguments(
            appointment_id="bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
            reference_title="Dentista",
        )


def test_registry_uses_provider_neutral_appointment_contracts() -> None:
    registry = ToolRegistry()

    assert registry.get("create_appointment").arguments_model is CreateAppointmentArguments
    assert registry.get("list_appointments").arguments_model is ListAppointmentsArguments
    assert registry.get("cancel_appointment").arguments_model is CancelAppointmentArguments
