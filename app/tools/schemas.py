from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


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


class TransactionData(BaseModel):
    transaction_id: str = Field(min_length=1)
    type: Literal["income", "expense"]
    amount: Decimal = Field(gt=0)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    occurred_at: datetime


class CreateTransactionArguments(BaseModel):
    type: Literal["income", "expense"]
    amount: Decimal = Field(gt=0)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    occurred_at: datetime


class ListTransactionsArguments(BaseModel):
    start_datetime: datetime
    end_datetime: datetime | None = None
    type: Literal["income", "expense"] | None = None
    category: str | None = None


class TransactionListResult(BaseModel):
    items: list[TransactionData]


class FinancialSummaryArguments(BaseModel):
    start_datetime: datetime
    end_datetime: datetime | None = None
    category: str | None = None


class FinancialSummaryResult(BaseModel):
    income_total: Decimal = Field(ge=0)
    expense_total: Decimal = Field(ge=0)
    balance: Decimal
