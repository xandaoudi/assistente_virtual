from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_session_factory
from app.notifications import FakeReminderNotificationAdapter, ReminderNotificationPort
from app.repositories import ReminderRepository
from app.workers.reminders import ReminderProcessor

REMINDER_PROCESSING_JOB_ID = "process_due_reminders"
SessionFactory = Callable[[], Session]
NotificationPortFactory = Callable[[], ReminderNotificationPort]
ProcessorFactory = Callable[[ReminderRepository, ReminderNotificationPort], ReminderProcessor]


class Scheduler(Protocol):
    def add_job(self, func: Callable[[], object], trigger: str, **kwargs: object) -> object: ...

    def start(self) -> None: ...

    def shutdown(self, wait: bool = True) -> None: ...


class ReminderScheduler:
    def __init__(
        self,
        session_factory: SessionFactory,
        notification_port_factory: NotificationPortFactory,
        interval_seconds: int,
        enabled: bool,
        scheduler: Scheduler | None = None,
        processor_factory: ProcessorFactory | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._notification_port_factory = notification_port_factory
        self._interval_seconds = interval_seconds
        self._enabled = enabled
        self._scheduler = scheduler or AsyncIOScheduler(timezone="America/Sao_Paulo")
        self._processor_factory = processor_factory or ReminderProcessor
        self._started = False

    def start(self) -> None:
        if not self._enabled or self._started:
            return
        self._scheduler.add_job(
            self.run_once,
            "interval",
            seconds=self._interval_seconds,
            id=REMINDER_PROCESSING_JOB_ID,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            next_run_time=datetime.now(UTC),
        )
        self._scheduler.start()
        self._started = True

    def shutdown(self) -> None:
        if not self._started:
            return
        self._scheduler.shutdown(wait=False)
        self._started = False

    async def run_once(self) -> None:
        session = self._session_factory()
        try:
            processor = self._processor_factory(
                ReminderRepository(session),
                self._notification_port_factory(),
            )
            await processor.process_due_reminders()
        finally:
            session.close()


def create_reminder_scheduler(settings: Settings) -> ReminderScheduler:
    return ReminderScheduler(
        session_factory=get_session_factory(),
        notification_port_factory=FakeReminderNotificationAdapter,
        interval_seconds=getattr(settings, "reminder_scheduler_interval_seconds", 60),
        enabled=getattr(settings, "reminder_scheduler_enabled", False),
    )
