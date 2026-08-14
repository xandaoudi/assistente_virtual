from sqlalchemy import DateTime, ForeignKeyConstraint, String, Text

from app.database import Base
from app.models import Reminder, ReminderStatus, User


def test_reminder_model_is_registered_in_metadata() -> None:
    assert "reminders" in Base.metadata.tables


def test_reminder_model_defines_allowed_statuses_and_timezone_aware_dates() -> None:
    assert {status.value for status in ReminderStatus} == {"pending", "sent", "cancelled"}
    assert Reminder.__table__.c.status.type.enums == ["pending", "sent", "cancelled"]
    assert all(
        isinstance(column.type, DateTime) and column.type.timezone is True
        for column in (
            Reminder.__table__.c.scheduled_at,
            Reminder.__table__.c.sent_at,
            Reminder.__table__.c.created_at,
            Reminder.__table__.c.updated_at,
        )
    )


def test_reminder_model_defines_specification_fields_relationship_and_indexes() -> None:
    foreign_keys = [
        constraint
        for constraint in Reminder.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert isinstance(Reminder.__table__.c.title.type, String)
    assert isinstance(Reminder.__table__.c.description.type, Text)
    assert Reminder.__table__.c.description.nullable is True
    assert Reminder.__table__.c.sent_at.nullable is True
    assert foreign_keys[0].elements[0].target_fullname == "users.id"
    assert foreign_keys[0].elements[0].ondelete == "CASCADE"
    assert Reminder.__table__.c.user_id.index is True
    assert Reminder.__table__.c.status.index is True
    assert Reminder.__table__.c.scheduled_at.index is True
    assert {index.name for index in Reminder.__table__.indexes} >= {
        "ix_reminders_status_scheduled_at"
    }
    assert Reminder.user.property.mapper.class_ is User
    assert User.reminders.property.mapper.class_ is Reminder
