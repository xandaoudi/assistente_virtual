from sqlalchemy import DateTime, ForeignKeyConstraint, String, Text

from app.database import Base
from app.models import Appointment, AppointmentStatus, User


def test_appointment_model_is_registered_in_metadata() -> None:
    assert "appointments" in Base.metadata.tables


def test_appointment_model_defines_allowed_status_and_timezone_aware_dates() -> None:
    assert {status.value for status in AppointmentStatus} == {
        "scheduled",
        "cancelled",
        "completed",
    }
    assert Appointment.__table__.c.status.type.enums == ["scheduled", "cancelled", "completed"]
    assert all(
        isinstance(column.type, DateTime) and column.type.timezone is True
        for column in (
            Appointment.__table__.c.start_at,
            Appointment.__table__.c.end_at,
            Appointment.__table__.c.created_at,
            Appointment.__table__.c.updated_at,
        )
    )


def test_appointment_model_defines_the_specification_fields_and_relationship() -> None:
    foreign_keys = [
        constraint
        for constraint in Appointment.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert isinstance(Appointment.__table__.c.title.type, String)
    assert isinstance(Appointment.__table__.c.description.type, Text)
    assert isinstance(Appointment.__table__.c.location.type, String)
    assert Appointment.__table__.c.description.nullable is True
    assert Appointment.__table__.c.location.nullable is True
    assert foreign_keys[0].elements[0].target_fullname == "users.id"
    assert foreign_keys[0].elements[0].ondelete == "CASCADE"
    assert Appointment.__table__.c.user_id.index is True
    assert Appointment.__table__.c.status.index is True
    assert Appointment.__table__.c.start_at.index is True
    assert Appointment.__table__.c.end_at.index is True
    assert Appointment.user.property.mapper.class_ is User
    assert User.appointments.property.mapper.class_ is Appointment
