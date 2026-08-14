from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models import Reminder, ReminderStatus
from app.repositories import ReminderNotFoundError, ReminderNotPendingError, ReminderRepository

START_AT = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
END_AT = datetime(2026, 8, 21, 12, tzinfo=timezone.utc)


def test_reminder_repository_creates_a_pending_reminder_for_the_requested_user() -> None:
    session = MagicMock()
    user_id = uuid4()

    reminder = ReminderRepository(session).create(
        user_id=user_id,
        title="Ligar para João",
        description="Confirmar consulta",
        scheduled_at=START_AT,
    )

    assert reminder.user_id == user_id
    assert reminder.title == "Ligar para João"
    assert reminder.status is ReminderStatus.PENDING
    session.add.assert_called_once_with(reminder)
    session.flush.assert_called_once_with()


def test_reminder_repository_lists_only_the_requested_user_with_optional_status_in_order() -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = []

    result = ReminderRepository(session).list_for_user(
        user_id=uuid4(),
        start_at=START_AT,
        end_at=END_AT,
        status=ReminderStatus.PENDING,
    )

    assert result == []
    rendered_statement = str(session.scalars.call_args.args[0])
    assert "reminders.user_id" in rendered_statement
    assert "reminders.scheduled_at >=" in rendered_statement
    assert "reminders.scheduled_at <=" in rendered_statement
    assert "reminders.status" in rendered_statement
    assert "ORDER BY reminders.scheduled_at ASC, reminders.id ASC" in rendered_statement


def test_reminder_repository_lists_only_pending_due_reminders_in_stable_order() -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = []

    result = ReminderRepository(session).list_due_pending(START_AT)

    assert result == []
    rendered_statement = str(session.scalars.call_args.args[0])
    assert "reminders.status" in rendered_statement
    assert "reminders.scheduled_at <=" in rendered_statement
    assert "ORDER BY reminders.scheduled_at ASC, reminders.id ASC" in rendered_statement


def test_reminder_repository_locks_due_pending_reminders_for_concurrent_processing() -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = []

    result = ReminderRepository(session).list_due_pending_for_processing(START_AT)

    assert result == []
    statement = session.scalars.call_args.args[0]
    assert statement._for_update_arg.skip_locked is True


def test_reminder_repository_marks_only_a_pending_reminder_for_its_user_as_sent() -> None:
    session = MagicMock()
    reminder = Reminder(
        id=uuid4(),
        user_id=uuid4(),
        title="Ligar para João",
        scheduled_at=START_AT,
    )
    session.execute.return_value.scalar_one_or_none.return_value = reminder
    sent_at = datetime(2026, 8, 20, 12, 1, tzinfo=timezone.utc)

    result = ReminderRepository(session).mark_as_sent_for_user(
        reminder.id, reminder.user_id, sent_at
    )

    assert result is reminder
    rendered_statement = str(session.execute.call_args.args[0])
    assert "reminders.id" in rendered_statement
    assert "reminders.user_id" in rendered_statement
    assert "reminders.status" in rendered_statement
    assert "sent_at" in rendered_statement


def test_reminder_repository_does_not_expose_or_transition_other_user_reminders() -> None:
    session = MagicMock()
    session.scalars.return_value.one_or_none.return_value = None
    session.execute.return_value.scalar_one_or_none.return_value = None
    repository = ReminderRepository(session)

    with pytest.raises(ReminderNotFoundError):
        repository.get_for_user(uuid4(), uuid4())
    with pytest.raises(ReminderNotFoundError):
        repository.mark_as_sent_for_user(uuid4(), uuid4(), START_AT)


def test_reminder_repository_rejects_a_second_or_non_pending_sent_transition() -> None:
    session = MagicMock()
    reminder = Reminder(
        id=uuid4(),
        user_id=uuid4(),
        title="Ligar para João",
        scheduled_at=START_AT,
        status=ReminderStatus.SENT,
    )
    session.execute.return_value.scalar_one_or_none.return_value = None
    session.scalars.return_value.one_or_none.return_value = reminder

    with pytest.raises(ReminderNotPendingError):
        ReminderRepository(session).mark_as_sent_for_user(reminder.id, reminder.user_id, START_AT)


def test_reminder_repository_rejects_invalid_datetimes() -> None:
    repository = ReminderRepository(MagicMock())

    with pytest.raises(ValueError):
        repository.create(uuid4(), "Ligar", None, datetime(2026, 8, 20, 12))
    with pytest.raises(ValueError):
        repository.list_for_user(uuid4(), START_AT, datetime(2026, 8, 20, 11))
    with pytest.raises(ValueError):
        repository.list_due_pending(datetime(2026, 8, 20, 12))
    with pytest.raises(ValueError):
        repository.mark_as_sent_for_user(uuid4(), uuid4(), datetime(2026, 8, 20, 12))
