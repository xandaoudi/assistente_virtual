import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import Appointment, AppointmentStatus, User
from app.repositories import AppointmentRepository
from app.services import AppointmentReference, AppointmentResolutionStatus, AppointmentService
from app.tools.schemas import (
    CancelAppointmentArguments,
    CreateAppointmentArguments,
    ListAppointmentsArguments,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TIMEZONE = ZoneInfo("America/Sao_Paulo")


@pytest.mark.integration
def test_appointment_service_persists_safe_creation_resolution_and_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    user_id = uuid4()
    session = get_session_factory()()
    try:
        session.add(User(id=user_id, name="Usuário de teste"))
        session.commit()
        service = AppointmentService(AppointmentRepository(session))
        first = service.create_appointment(
            user_id,
            CreateAppointmentArguments(
                title="Dentista", start_datetime="2026-08-20T15:00:00-03:00"
            ),
        )
        second = service.create_appointment(
            user_id,
            CreateAppointmentArguments(
                title="Dentista", start_datetime="2026-08-21T15:00:00-03:00"
            ),
        )

        listed = service.list_appointments(
            user_id,
            ListAppointmentsArguments(
                start_datetime="2026-08-20T00:00:00-03:00",
                end_datetime="2026-08-22T00:00:00-03:00",
            ),
        )
        ambiguous = service.resolve_cancellation_reference(
            user_id,
            AppointmentReference(title="dentista"),
        )
        unique = service.resolve_cancellation_reference(
            user_id,
            AppointmentReference(
                title="dentista",
                start_datetime=datetime(2026, 8, 20, 0, tzinfo=TIMEZONE),
                end_datetime=datetime(2026, 8, 20, 23, 59, tzinfo=TIMEZONE),
            ),
        )

        assert [appointment.appointment_id for appointment in listed.items] == [
            first.appointment_id,
            second.appointment_id,
        ]
        assert ambiguous.status is AppointmentResolutionStatus.AMBIGUOUS
        assert ambiguous.appointment_id is None
        assert all(
            session.get(Appointment, appointment_id).status is AppointmentStatus.SCHEDULED
            for appointment_id in (first.appointment_id, second.appointment_id)
        )
        assert unique.status is AppointmentResolutionStatus.UNIQUE
        assert unique.appointment_id is not None

        service.cancel_appointment(
            user_id,
            CancelAppointmentArguments(appointment_id=unique.appointment_id),
        )

        assert session.get(Appointment, unique.appointment_id).status is AppointmentStatus.CANCELLED
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == user_id))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
