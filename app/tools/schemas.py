from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.finance import FINANCIAL_CATEGORIES, TRANSACTION_TYPES


class AppointmentData(BaseModel):
    appointment_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    start_datetime: datetime
    end_datetime: datetime | None = None
    location: str | None = None


class CreateAppointmentArguments(BaseModel):
    title: str = Field(min_length=1)
    start_datetime: datetime
    description: str | None = None
    end_datetime: datetime | None = None
    location: str | None = None


class ListAppointmentsArguments(BaseModel):
    start_datetime: datetime
    end_datetime: datetime | None = None


class CancelAppointmentArguments(BaseModel):
    appointment_id: str = Field(min_length=1)


class AppointmentListResult(BaseModel):
    items: list[AppointmentData]


class ReminderData(BaseModel):
    reminder_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    scheduled_at: datetime
    status: Literal["pending", "sent", "cancelled"]


class CreateReminderArguments(BaseModel):
    title: str = Field(min_length=1)
    scheduled_at: datetime
    description: str | None = None


class ListRemindersArguments(BaseModel):
    start_datetime: datetime
    end_datetime: datetime | None = None


class CancelReminderArguments(BaseModel):
    reminder_id: str = Field(min_length=1)


class ReminderListResult(BaseModel):
    items: list[ReminderData]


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
