from uuid import UUID, uuid4

import pytest

from app.notifications import (
    FakeReminderNotificationAdapter,
    ReminderDeliveryStatus,
    ReminderNotificationPort,
)
from app.tools.schemas import ReminderNotification

REMINDER_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")


def create_notification(reminder_id: UUID = REMINDER_ID) -> ReminderNotification:
    return ReminderNotification(
        reminder_id=reminder_id,
        user_id=uuid4(),
        content="Lembrete: ligar para João.",
    )


async def test_fake_notification_adapter_delivers_without_network_with_reminder_id_as_key() -> None:
    adapter: ReminderNotificationPort = FakeReminderNotificationAdapter()
    notification = create_notification()

    result = await adapter.deliver(notification)

    assert result.reminder_id == notification.reminder_id
    assert result.status is ReminderDeliveryStatus.SUCCESS
    assert result.is_success is True
    assert adapter.notifications == (notification,)


@pytest.mark.parametrize(
    "status",
    [ReminderDeliveryStatus.TRANSIENT_FAILURE, ReminderDeliveryStatus.PERMANENT_FAILURE],
)
async def test_fake_notification_adapter_returns_controlled_sanitized_failures(
    status: ReminderDeliveryStatus,
) -> None:
    notification = create_notification()
    adapter = FakeReminderNotificationAdapter({notification.reminder_id: status})

    result = await adapter.deliver(notification)

    assert result.reminder_id == notification.reminder_id
    assert result.status is status
    assert result.is_success is False
    assert result.model_dump(mode="json") == {
        "reminder_id": str(notification.reminder_id),
        "status": status.value,
    }
