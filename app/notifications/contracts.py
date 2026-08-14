from __future__ import annotations

from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.tools.schemas import ReminderNotification


class ReminderDeliveryStatus(StrEnum):
    SUCCESS = "success"
    TRANSIENT_FAILURE = "transient_failure"
    PERMANENT_FAILURE = "permanent_failure"


class ReminderDeliveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reminder_id: UUID
    status: ReminderDeliveryStatus

    @property
    def is_success(self) -> bool:
        return self.status is ReminderDeliveryStatus.SUCCESS


class ReminderNotificationPort(Protocol):
    async def deliver(self, notification: ReminderNotification) -> ReminderDeliveryResult: ...
