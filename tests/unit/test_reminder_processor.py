import logging
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.models import Reminder, ReminderStatus
from app.notifications import ReminderDeliveryResult, ReminderDeliveryStatus
from app.repositories import ReminderNotPendingError
from app.workers import ReminderProcessingObservability, ReminderProcessingReport, ReminderProcessor

NOW = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
REMINDER_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")


def create_reminder(description: str | None = "Confirmar consulta") -> Reminder:
    return Reminder(
        id=REMINDER_ID,
        user_id=uuid4(),
        title="Ligar para João",
        description=description,
        scheduled_at=NOW,
        status=ReminderStatus.PENDING,
    )


async def test_processor_sends_due_reminders_and_marks_them_sent_only_after_success() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.return_value = [reminder]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(
            reminder_id=reminder.id,
            status=ReminderDeliveryStatus.SUCCESS,
        )
    )
    processor = ReminderProcessor(repository, notification_port, clock=lambda: NOW)

    report = await processor.process_due_reminders()

    assert report == ReminderProcessingReport(found=1, sent=1, failed=0, skipped=0)
    notification = notification_port.deliver.call_args.args[0]
    assert notification.reminder_id == reminder.id
    assert notification.user_id == reminder.user_id
    assert notification.content == "Lembrete: Ligar para João\nConfirmar consulta"
    repository.mark_as_sent_for_user.assert_called_once_with(reminder.id, reminder.user_id, NOW)
    repository.commit.assert_called_once_with()


@pytest.mark.parametrize(
    "status",
    [ReminderDeliveryStatus.TRANSIENT_FAILURE, ReminderDeliveryStatus.PERMANENT_FAILURE],
)
async def test_processor_keeps_reminders_pending_when_delivery_fails(
    status: ReminderDeliveryStatus,
) -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.return_value = [reminder]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(reminder_id=reminder.id, status=status)
    )

    processor = ReminderProcessor(repository, notification_port, clock=lambda: NOW)

    report = await processor.process_due_reminders()

    assert report == ReminderProcessingReport(found=1, sent=0, failed=1, skipped=0)
    repository.mark_as_sent_for_user.assert_not_called()
    repository.commit.assert_called_once_with()


async def test_processor_keeps_reminders_pending_when_delivery_raises() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.return_value = [reminder]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(side_effect=RuntimeError("token=secret"))

    processor = ReminderProcessor(repository, notification_port, clock=lambda: NOW)

    report = await processor.process_due_reminders()

    assert report == ReminderProcessingReport(found=1, sent=0, failed=1, skipped=0)
    repository.mark_as_sent_for_user.assert_not_called()
    repository.commit.assert_called_once_with()


async def test_processor_skips_a_reminder_if_its_state_changes_before_transition() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.return_value = [reminder]
    repository.mark_as_sent_for_user.side_effect = ReminderNotPendingError("state changed")
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(
            reminder_id=reminder.id,
            status=ReminderDeliveryStatus.SUCCESS,
        )
    )

    processor = ReminderProcessor(repository, notification_port, clock=lambda: NOW)

    report = await processor.process_due_reminders()

    assert report == ReminderProcessingReport(found=1, sent=0, failed=0, skipped=1)
    repository.commit.assert_called_once_with()


async def test_processor_does_not_mark_a_reminder_sent_for_a_mismatched_delivery_result() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.return_value = [reminder]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(
            reminder_id=uuid4(),
            status=ReminderDeliveryStatus.SUCCESS,
        )
    )

    report = await ReminderProcessor(
        repository, notification_port, clock=lambda: NOW
    ).process_due_reminders()

    assert report == ReminderProcessingReport(found=1, sent=0, failed=1, skipped=0)
    repository.mark_as_sent_for_user.assert_not_called()


async def test_processor_does_not_redeliver_reminders_absent_from_a_later_due_query() -> None:
    repository = MagicMock()
    reminder = create_reminder()
    repository.list_due_pending_for_processing.side_effect = [[reminder], []]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(
            reminder_id=reminder.id,
            status=ReminderDeliveryStatus.SUCCESS,
        )
    )
    processor = ReminderProcessor(repository, notification_port, clock=lambda: NOW)

    first = await processor.process_due_reminders()
    second = await processor.process_due_reminders()

    assert first == ReminderProcessingReport(found=1, sent=1, failed=0, skipped=0)
    assert second == ReminderProcessingReport(found=0, sent=0, failed=0, skipped=0)
    notification_port.deliver.assert_awaited_once()


async def test_processor_logs_safe_scheduling_delivery_failure_and_duration() -> None:
    logger = MagicMock(spec=logging.Logger)
    observability = ReminderProcessingObservability(
        logger=logger,
        timestamp_factory=lambda: NOW,
        latency_clock=iter([10.0, 10.125]).__next__,
    )
    repository = MagicMock()
    reminder = create_reminder(description="conteúdo privado")
    repository.list_due_pending_for_processing.return_value = [reminder]
    notification_port = MagicMock()
    notification_port.deliver = AsyncMock(
        return_value=ReminderDeliveryResult(
            reminder_id=reminder.id,
            status=ReminderDeliveryStatus.TRANSIENT_FAILURE,
        )
    )

    await ReminderProcessor(
        repository,
        notification_port,
        clock=lambda: NOW,
        observability=observability,
    ).process_due_reminders()

    scheduled_record = logger.info.call_args_list[0].kwargs["extra"]
    failed_record = logger.info.call_args_list[1].kwargs["extra"]
    assert scheduled_record["status"] == "scheduled"
    assert failed_record["status"] == "transient_failure"
    assert failed_record["duration_ms"] == 125
    assert "conteúdo privado" not in str(logger.call_args_list)
