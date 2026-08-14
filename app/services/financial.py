from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from app.models import Transaction, TransactionType
from app.repositories import TransactionRepository
from app.tools.schemas import (
    CreateTransactionArguments,
    FinancialSummaryArguments,
    FinancialSummaryResult,
    ListTransactionsArguments,
    TransactionData,
    TransactionListResult,
)


class FinancialService:
    def __init__(self, transaction_repository: TransactionRepository) -> None:
        self._transaction_repository = transaction_repository

    def create_transaction(
        self,
        user_id: UUID,
        arguments: CreateTransactionArguments,
    ) -> TransactionData:
        transaction = self._transaction_repository.create(
            user_id=user_id,
            transaction_type=TransactionType(arguments.type),
            amount=arguments.amount,
            description=arguments.description,
            category=arguments.category,
            occurred_at=_normalize_datetime(arguments.occurred_at),
        )
        self._transaction_repository.commit()
        return _to_transaction_data(transaction)

    def list_transactions(
        self,
        user_id: UUID,
        arguments: ListTransactionsArguments,
    ) -> TransactionListResult:
        start_datetime, end_datetime = _normalize_datetime_range(
            arguments.start_datetime,
            arguments.end_datetime,
        )
        transactions = self._transaction_repository.list_for_user(
            user_id=user_id,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            transaction_type=(
                TransactionType(arguments.type) if arguments.type is not None else None
            ),
            category=arguments.category,
        )
        return TransactionListResult(
            items=[_to_transaction_data(transaction) for transaction in transactions]
        )

    def summarize_finances(
        self,
        user_id: UUID,
        arguments: FinancialSummaryArguments,
    ) -> FinancialSummaryResult:
        start_datetime, end_datetime = _normalize_datetime_range(
            arguments.start_datetime,
            arguments.end_datetime,
        )
        summary = self._transaction_repository.summarize_for_user(
            user_id=user_id,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            category=arguments.category,
        )
        return FinancialSummaryResult(
            income_total=summary.income_total,
            expense_total=summary.expense_total,
            balance=summary.balance,
        )


def _to_transaction_data(transaction: Transaction) -> TransactionData:
    return TransactionData(
        transaction_id=str(transaction.id),
        type=transaction.type.value,
        amount=transaction.amount,
        description=transaction.description,
        category=transaction.category,
        occurred_at=transaction.occurred_at,
    )


def _normalize_datetime_range(
    start_datetime: datetime,
    end_datetime: datetime | None,
) -> tuple[datetime, datetime | None]:
    normalized_start = _normalize_datetime(start_datetime)
    normalized_end = _normalize_datetime(end_datetime) if end_datetime is not None else None
    if normalized_end is not None and normalized_end < normalized_start:
        raise ValueError("A data final deve ser posterior à data inicial.")
    return normalized_start, normalized_end


def _normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("A data deve incluir timezone.")
    return value.astimezone(timezone.utc)
