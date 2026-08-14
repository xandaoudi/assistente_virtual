from unittest.mock import AsyncMock, MagicMock

from app.notifications import FakeReminderNotificationAdapter
from app.workers.scheduler import REMINDER_PROCESSING_JOB_ID, ReminderScheduler


def create_scheduler(
    *,
    enabled: bool = True,
    session_factory: MagicMock | None = None,
    scheduler: MagicMock | None = None,
    processor_factory: MagicMock | None = None,
) -> tuple[ReminderScheduler, MagicMock, MagicMock, MagicMock]:
    session_factory = session_factory or MagicMock()
    scheduler = scheduler or MagicMock()
    processor_factory = processor_factory or MagicMock()
    return (
        ReminderScheduler(
            session_factory=session_factory,
            notification_port_factory=FakeReminderNotificationAdapter,
            interval_seconds=60,
            enabled=enabled,
            scheduler=scheduler,
            processor_factory=processor_factory,
        ),
        session_factory,
        scheduler,
        processor_factory,
    )


def test_scheduler_registers_one_immediate_interval_job_and_starts_once() -> None:
    reminder_scheduler, _, scheduler, _ = create_scheduler()

    reminder_scheduler.start()
    reminder_scheduler.start()

    scheduler.add_job.assert_called_once()
    assert scheduler.add_job.call_args.args[1] == "interval"
    assert scheduler.add_job.call_args.kwargs["id"] == REMINDER_PROCESSING_JOB_ID
    assert scheduler.add_job.call_args.kwargs["seconds"] == 60
    assert scheduler.add_job.call_args.kwargs["replace_existing"] is True
    assert scheduler.add_job.call_args.kwargs["max_instances"] == 1
    assert scheduler.add_job.call_args.kwargs["next_run_time"] is not None
    scheduler.start.assert_called_once_with()


def test_disabled_scheduler_does_not_start_or_register_background_work() -> None:
    reminder_scheduler, _, scheduler, _ = create_scheduler(enabled=False)

    reminder_scheduler.start()
    reminder_scheduler.shutdown()

    scheduler.add_job.assert_not_called()
    scheduler.start.assert_not_called()
    scheduler.shutdown.assert_not_called()


async def test_scheduler_opens_and_closes_a_fresh_session_for_each_execution() -> None:
    first_session = MagicMock()
    second_session = MagicMock()
    session_factory = MagicMock(side_effect=[first_session, second_session])
    processor = MagicMock()
    processor.process_due_reminders = AsyncMock()
    processor_factory = MagicMock(return_value=processor)
    reminder_scheduler, _, _, _ = create_scheduler(
        session_factory=session_factory,
        processor_factory=processor_factory,
    )

    await reminder_scheduler.run_once()
    await reminder_scheduler.run_once()

    assert session_factory.call_count == 2
    assert processor_factory.call_count == 2
    first_session.close.assert_called_once_with()
    second_session.close.assert_called_once_with()
    assert processor.process_due_reminders.await_count == 2


def test_scheduler_stops_only_after_it_has_started() -> None:
    reminder_scheduler, _, scheduler, _ = create_scheduler()

    reminder_scheduler.shutdown()
    reminder_scheduler.start()
    reminder_scheduler.shutdown()
    reminder_scheduler.shutdown()

    scheduler.shutdown.assert_called_once_with(wait=False)
