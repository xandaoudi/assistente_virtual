from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.finance import FINANCIAL_CATEGORIES, TRANSACTION_TYPES

APPOINTMENT_TIMEZONE = ZoneInfo("America/Sao_Paulo")
REMINDER_TIMEZONE = ZoneInfo("America/Sao_Paulo")


class AppointmentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("title", "appointment_id", mode="before", check_fields=False)
    @classmethod
    def normalize_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("O campo de texto não pode estar vazio.")
        return value

    @field_validator("description", "location", mode="before", check_fields=False)
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("O campo de texto não pode estar vazio.")
        return value

    @field_validator("start_datetime", "end_datetime", mode="after", check_fields=False)
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A data deve incluir timezone.")
        return value.astimezone(APPOINTMENT_TIMEZONE)


class AppointmentData(AppointmentSchema):
    appointment_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    start_datetime: datetime


class CreateAppointmentArguments(AppointmentSchema):
    title: str = Field(min_length=1, max_length=255)
    start_datetime: datetime
    description: str | None = None
    end_datetime: datetime | None = None
    location: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "CreateAppointmentArguments":
        if self.end_datetime is not None and self.end_datetime <= self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class ListAppointmentsArguments(AppointmentSchema):
    start_datetime: datetime
    end_datetime: datetime | None = None

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "ListAppointmentsArguments":
        if self.end_datetime is not None and self.end_datetime <= self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class CancelAppointmentArguments(AppointmentSchema):
    appointment_id: UUID | None = None
    reference_title: str | None = Field(default=None, max_length=255)
    start_datetime: datetime | None = None
    end_datetime: datetime | None = None

    @field_validator("reference_title", mode="before")
    @classmethod
    def normalize_reference_title(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("A referência do compromisso não pode estar vazia.")
        return value

    @model_validator(mode="after")
    def validate_reference(self) -> "CancelAppointmentArguments":
        has_reference = self.reference_title is not None
        has_interval = self.start_datetime is not None or self.end_datetime is not None
        if self.appointment_id is not None:
            if has_reference or has_interval:
                raise ValueError("O cancelamento deve usar um identificador ou uma referência.")
            return self
        if not has_reference:
            raise ValueError("O cancelamento exige um identificador ou uma referência.")
        if self.start_datetime is None and self.end_datetime is None:
            return self
        if self.start_datetime is None or self.end_datetime is None:
            raise ValueError("O intervalo de referência deve possuir início e fim.")
        if self.end_datetime <= self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class AppointmentListResult(BaseModel):
    items: list[AppointmentData]


class ReminderSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("title", "reminder_id", "content", mode="before", check_fields=False)
    @classmethod
    def normalize_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("O campo de texto não pode estar vazio.")
        return value

    @field_validator("description", mode="before", check_fields=False)
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("O campo de texto não pode estar vazio.")
        return value

    @field_validator("scheduled_at", mode="after", check_fields=False)
    @classmethod
    def normalize_scheduled_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A data deve incluir timezone.")
        return value.astimezone(REMINDER_TIMEZONE)


class ReminderData(ReminderSchema):
    reminder_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    scheduled_at: datetime
    status: Literal["pending", "sent", "cancelled"]


class CreateReminderArguments(ReminderSchema):
    title: str = Field(min_length=1, max_length=255)
    scheduled_at: datetime
    description: str | None = Field(default=None, max_length=4000)


class ListRemindersArguments(ReminderSchema):
    start_datetime: datetime
    end_datetime: datetime | None = None

    @field_validator("start_datetime", "end_datetime", mode="after")
    @classmethod
    def normalize_datetime_range_value(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A data deve incluir timezone.")
        return value.astimezone(REMINDER_TIMEZONE)

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "ListRemindersArguments":
        if self.end_datetime is not None and self.end_datetime <= self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class CancelReminderArguments(ReminderSchema):
    reminder_id: str = Field(min_length=1, max_length=64)


class ReminderListResult(ReminderSchema):
    items: list[ReminderData]


class DueReminder(ReminderSchema):
    reminder_id: UUID
    user_id: UUID
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    scheduled_at: datetime
    status: Literal["pending"]


class ReminderNotification(ReminderSchema):
    reminder_id: UUID
    user_id: UUID
    content: str = Field(min_length=1, max_length=4000)


class BillData(BaseModel):
    bill_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    due_date: date
    status: Literal["pending", "paid", "overdue", "cancelled"]


class CreateBillArguments(BaseModel):
    description: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    due_date: date
    recurring: bool
    category: str | None = None
    recurrence_rule: str | None = None


class ListBillsArguments(BaseModel):
    start_date: date
    end_date: date | None = None
    status: Literal["pending", "paid", "overdue", "cancelled"] | None = None


class MarkBillAsPaidArguments(BaseModel):
    bill_id: str = Field(min_length=1)
    paid_at: datetime


class BillListResult(BaseModel):
    items: list[BillData]


TransactionType = Literal[*TRANSACTION_TYPES]
FinancialCategory = Literal[*FINANCIAL_CATEGORIES]


class FinancialSchema(BaseModel):
    @field_validator(
        "amount", "income_total", "expense_total", "balance", mode="before", check_fields=False
    )
    @classmethod
    def reject_float_values(cls, value: object) -> object:
        if isinstance(value, float):
            raise ValueError("Valores monetários devem ser decimais.")
        return value

    @field_validator("description", mode="before", check_fields=False)
    @classmethod
    def normalize_description(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("A descrição não pode estar vazia.")
        return value

    @field_validator("category", mode="before", check_fields=False)
    @classmethod
    def normalize_category(cls, value: object) -> object:
        return value.strip().casefold() if isinstance(value, str) else value

    @field_validator(
        "occurred_at", "start_datetime", "end_datetime", mode="after", check_fields=False
    )
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("A data deve incluir timezone.")
        return value


class TransactionData(FinancialSchema):
    transaction_id: str = Field(min_length=1)
    type: TransactionType
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    description: str = Field(min_length=1)
    category: FinancialCategory
    occurred_at: datetime


class CreateTransactionArguments(FinancialSchema):
    type: TransactionType
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    description: str = Field(min_length=1)
    category: FinancialCategory
    occurred_at: datetime


class ListTransactionsArguments(FinancialSchema):
    start_datetime: datetime
    end_datetime: datetime | None = None
    type: TransactionType | None = None
    category: FinancialCategory | None = None

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "ListTransactionsArguments":
        if self.end_datetime is not None and self.end_datetime < self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class TransactionListResult(BaseModel):
    items: list[TransactionData]


class FinancialSummaryArguments(FinancialSchema):
    start_datetime: datetime
    end_datetime: datetime | None = None
    category: FinancialCategory | None = None

    @model_validator(mode="after")
    def validate_datetime_range(self) -> "FinancialSummaryArguments":
        if self.end_datetime is not None and self.end_datetime < self.start_datetime:
            raise ValueError("A data final deve ser posterior à data inicial.")
        return self


class FinancialSummaryResult(FinancialSchema):
    income_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    expense_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    balance: Decimal = Field(max_digits=14, decimal_places=2)
