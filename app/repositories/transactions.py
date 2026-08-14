from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric, case, func, literal, select
from sqlalchemy.orm import Session

from app.models import Transaction, TransactionType
from app.repositories.base import Repository

ZERO_AMOUNT = Decimal("0.00")


@dataclass(frozen=True)
class TransactionSummary:
    income_total: Decimal
    expense_total: Decimal
    balance: Decimal


class TransactionRepository(Repository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create(
        self,
        user_id: UUID,
        transaction_type: TransactionType,
        amount: Decimal,
        description: str,
        category: str,
        occurred_at: datetime,
    ) -> Transaction:
        transaction = Transaction(
            user_id=user_id,
            type=transaction_type,
            amount=amount,
            description=description,
            category=category,
            occurred_at=occurred_at,
        )
        self._session.add(transaction)
        self._session.flush()
        return transaction

    def list_for_user(
        self,
        user_id: UUID,
        start_datetime: datetime,
        end_datetime: datetime | None = None,
        transaction_type: TransactionType | None = None,
        category: str | None = None,
    ) -> list[Transaction]:
        filters = self._build_filters(
            user_id=user_id,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            category=category,
        )
        if transaction_type is not None:
            filters.append(Transaction.type == transaction_type)
        statement = (
            select(Transaction)
            .where(*filters)
            .order_by(Transaction.occurred_at.asc(), Transaction.id.asc())
        )
        return list(self._session.scalars(statement).all())

    def summarize_for_user(
        self,
        user_id: UUID,
        start_datetime: datetime,
        end_datetime: datetime | None = None,
        category: str | None = None,
    ) -> TransactionSummary:
        filters = self._build_filters(
            user_id=user_id,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            category=category,
        )
        zero_amount = literal(ZERO_AMOUNT, type_=Numeric(14, 2))
        income_total = func.coalesce(
            func.sum(
                case(
                    (Transaction.type == TransactionType.INCOME, Transaction.amount),
                    else_=zero_amount,
                )
            ),
            zero_amount,
        )
        expense_total = func.coalesce(
            func.sum(
                case(
                    (Transaction.type == TransactionType.EXPENSE, Transaction.amount),
                    else_=zero_amount,
                )
            ),
            zero_amount,
        )
        statement = select(
            income_total.label("income_total"),
            expense_total.label("expense_total"),
            (income_total - expense_total).label("balance"),
        ).where(*filters)
        income, expense, balance = self._session.execute(statement).one()
        return TransactionSummary(
            income_total=Decimal(income),
            expense_total=Decimal(expense),
            balance=Decimal(balance),
        )

    @staticmethod
    def _build_filters(
        user_id: UUID,
        start_datetime: datetime,
        end_datetime: datetime | None,
        category: str | None,
    ) -> list[object]:
        _validate_datetime_range(start_datetime, end_datetime)
        filters: list[object] = [
            Transaction.user_id == user_id,
            Transaction.occurred_at >= start_datetime,
        ]
        if end_datetime is not None:
            filters.append(Transaction.occurred_at <= end_datetime)
        if category is not None:
            filters.append(Transaction.category == category)
        return filters


def _validate_datetime_range(start_datetime: datetime, end_datetime: datetime | None) -> None:
    if start_datetime.tzinfo is None or start_datetime.utcoffset() is None:
        raise ValueError("A data inicial deve incluir timezone.")
    if end_datetime is not None and (
        end_datetime.tzinfo is None or end_datetime.utcoffset() is None
    ):
        raise ValueError("A data final deve incluir timezone.")
    if end_datetime is not None and end_datetime < start_datetime:
        raise ValueError("A data final deve ser posterior à data inicial.")
