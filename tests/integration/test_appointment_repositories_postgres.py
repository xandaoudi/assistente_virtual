import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import Appointment, AppointmentStatus, User
from app.repositories import (
    AppointmentAlreadyCancelledError,
    AppointmentNotFoundError,
    AppointmentRepository,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
START_AT = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
END_AT = datetime(2026, 8, 27, 12, tzinfo=timezone.utc)


@pytest.mark.integration
def test_appointment_repository_isolates_users_and_preserves_cancelled_history(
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

    user_ids = (uuid4(), uuid4())
    session = get_session_factory()()
    try:
        session.add_all(
            [User(id=user_id, name=f"Usuário {index}") for index, user_id in enumerate(user_ids)]
        )
        repository = AppointmentRepository(session)
        first = repository.create(
            user_ids[0],
            "Primeiro",
            None,
            None,
            START_AT,
            datetime(2026, 8, 20, 13, tzinfo=timezone.utc),
        )
        second = repository.create(
            user_ids[0], "Segundo", None, None, datetime(2026, 8, 21, 12, tzinfo=timezone.utc), None
        )
        other_user = repository.create(user_ids[1], "Privado", None, None, START_AT, None)
        repository.commit()
        session.expire_all()

        assert [
            appointment.id
            for appointment in repository.list_for_user(user_ids[0], START_AT, END_AT)
        ] == [
            first.id,
            second.id,
        ]
        with pytest.raises(AppointmentNotFoundError):
            repository.get_for_user(other_user.id, user_ids[0])
        with pytest.raises(AppointmentNotFoundError):
            repository.cancel_for_user(other_user.id, user_ids[0])

        cancelled = repository.cancel_for_user(first.id, user_ids[0])
        repository.commit()
        session.expire_all()

        assert cancelled.status is AppointmentStatus.CANCELLED
        assert session.get(Appointment, first.id) is not None
        assert session.get(Appointment, first.id).status is AppointmentStatus.CANCELLED
        assert [
            appointment.id
            for appointment in repository.list_for_user(user_ids[0], START_AT, END_AT)
        ] == [second.id]
        with pytest.raises(AppointmentAlreadyCancelledError):
            repository.cancel_for_user(first.id, user_ids[0])
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id.in_(user_ids)))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
