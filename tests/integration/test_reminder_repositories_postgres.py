import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import ReminderStatus, User
from app.repositories import ReminderNotFoundError, ReminderNotPendingError, ReminderRepository

PROJECT_ROOT = Path(__file__).resolve().parents[2]
START_AT = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)


@pytest.mark.integration
def test_reminder_repository_isolates_users_and_transitions_only_pending_due_items(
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
        repository = ReminderRepository(session)
        due = repository.create(user_ids[0], "Vencido", None, START_AT)
        future = repository.create(user_ids[0], "Futuro", None, START_AT + timedelta(days=1))
        sent = repository.create(user_ids[0], "Enviado", None, START_AT - timedelta(hours=1))
        cancelled = repository.create(
            user_ids[0], "Cancelado", None, START_AT - timedelta(minutes=1)
        )
        other_user = repository.create(user_ids[1], "Privado", None, START_AT)
        sent.status = ReminderStatus.SENT
        sent.sent_at = START_AT
        cancelled.status = ReminderStatus.CANCELLED
        repository.commit()
        session.expire_all()

        assert [
            reminder.id
            for reminder in repository.list_for_user(
                user_ids[0], START_AT - timedelta(days=1), START_AT + timedelta(days=2)
            )
        ] == [sent.id, cancelled.id, due.id, future.id]
        assert [reminder.id for reminder in repository.list_due_pending(START_AT)] == [due.id]
        with pytest.raises(ReminderNotFoundError):
            repository.get_for_user(other_user.id, user_ids[0])
        with pytest.raises(ReminderNotFoundError):
            repository.mark_as_sent_for_user(other_user.id, user_ids[0], START_AT)

        updated = repository.mark_as_sent_for_user(due.id, user_ids[0], START_AT)
        repository.commit()
        session.expire_all()

        assert updated.status is ReminderStatus.SENT
        assert updated.sent_at == START_AT
        assert repository.list_due_pending(START_AT) == []
        with pytest.raises(ReminderNotPendingError):
            repository.mark_as_sent_for_user(due.id, user_ids[0], START_AT)
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id.in_(user_ids)))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
