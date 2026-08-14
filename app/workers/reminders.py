from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from app.models import Reminder
from app.notifications import ReminderNotificationPort
from app.repositories import ReminderNotFoundError, ReminderNotPendingError, ReminderRepository
from app.tools.schemas import DueReminder, ReminderNotification

Clock = Callable[[], datetime]
LatencyClock = Callable[[], float]


@dataclass(frozen=True)
class ReminderProcessingReport:
    found: int
    sent: int
    failed: int
    skipped: int


class ReminderProcessingObservability:
    def __init__(
        self,
        logger: logging.Logger | None = None,
        timestamp_factory: Clock | None = None,
        latency_clock: LatencyClock | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger("app.reminders")
        self._timestamp_factory = timestamp_factory or (lambda: datetime.now(UTC))
        self._latency_clock = latency_clock or perf_counter

    def start_latency_measurement(self) -> float:
        return self._latency_clock()

    def log_scheduled(self, reminder: DueReminder) -> None:
        self._logger.info(
            "reminder_due_processing_started",
            extra=self._record(
                reminder_id=reminder.reminder_id,
                user_id=reminder.user_id,
                status="scheduled",
                duration_ms=None,
            ),
        )

    def log_delivery_result(
        self,
        reminder: DueReminder,
        status: str,
        started_at: float,
    ) -> None:
        self._logger.info(
            "reminder_delivery_finished",
            extra=self._record(
                reminder_id=reminder.reminder_id,
                user_id=reminder.user_id,
                status=status,
                duration_ms=round((self._latency_clock() - started_at) * 1000),
            ),
        )

    def _record(
        self,
        reminder_id: UUID,
        user_id: UUID,
        status: str,
        duration_ms: int | None,
    ) -> dict[str, object]:
        return {
            "timestamp": self._timestamp_factory().astimezone(UTC).isoformat(),
            "reminder_id": str(reminder_id),
            "user_id": str(user_id),
            "status": status,
            "duration_ms": duration_ms,
        }


class ReminderProcessor:
    def __init__(
        self,
        reminder_repository: ReminderRepository,
        notification_port: ReminderNotificationPort,
        clock: Clock | None = None,
        observability: ReminderProcessingObservability | None = None,
    ) -> None:
        self._reminder_repository = reminder_repository
        self._notification_port = notification_port
        self._clock = clock or (lambda: datetime.now(UTC))
        self._observability = observability or ReminderProcessingObservability()

    async def process_due_reminders(self) -> ReminderProcessingReport:
        reminders = self._reminder_repository.list_due_pending_for_processing(self._clock())
        sent = 0
        failed = 0
        skipped = 0

        for reminder in reminders:
            due_reminder = _to_due_reminder(reminder)
            self._observability.log_scheduled(due_reminder)
            started_at = self._observability.start_latency_measurement()
            try:
                result = await self._notification_port.deliver(_to_notification(due_reminder))
            except Exception:
                failed += 1
                self._observability.log_delivery_result(
                    due_reminder, "unexpected_failure", started_at
                )
                continue

            self._observability.log_delivery_result(due_reminder, result.status.value, started_at)
            if not result.is_success or result.reminder_id != reminder.id:
                failed += 1
                continue

            try:
                self._reminder_repository.mark_as_sent_for_user(
                    reminder.id,
                    reminder.user_id,
                    self._clock(),
                )
            except (ReminderNotFoundError, ReminderNotPendingError):
                skipped += 1
                continue
            sent += 1

        self._reminder_repository.commit()
        return ReminderProcessingReport(
            found=len(reminders),
            sent=sent,
            failed=failed,
            skipped=skipped,
        )


def _to_due_reminder(reminder: Reminder) -> DueReminder:
    return DueReminder(
        reminder_id=reminder.id,
        user_id=reminder.user_id,
        title=reminder.title,
        description=reminder.description,
        scheduled_at=reminder.scheduled_at,
        status=reminder.status.value,
    )


def _to_notification(reminder: DueReminder) -> ReminderNotification:
    content = f"Lembrete: {reminder.title}"
    if reminder.description is not None:
        content = f"{content}\n{reminder.description}"
    return ReminderNotification(
        reminder_id=reminder.reminder_id,
        user_id=reminder.user_id,
        content=content[:4000],
    )
