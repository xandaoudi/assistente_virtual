from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from app.notifications.contracts import (
    ReminderDeliveryResult,
    ReminderDeliveryStatus,
)
from app.tools.schemas import ReminderNotification


class FakeReminderNotificationAdapter:
    def __init__(self, outcomes: Mapping[UUID, ReminderDeliveryStatus] | None = None) -> None:
        self._outcomes = dict(outcomes or {})
        self._notifications: list[ReminderNotification] = []

    @property
    def notifications(self) -> tuple[ReminderNotification, ...]:
        return tuple(self._notifications)

    async def deliver(self, notification: ReminderNotification) -> ReminderDeliveryResult:
        self._notifications.append(notification)
        return ReminderDeliveryResult(
            reminder_id=notification.reminder_id,
            status=self._outcomes.get(notification.reminder_id, ReminderDeliveryStatus.SUCCESS),
        )
