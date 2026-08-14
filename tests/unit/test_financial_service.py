from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models import Transaction, TransactionType
from app.repositories import TransactionRepository, TransactionSummary
from app.services import FinancialService
from app.tools.schemas import (
    CreateTransactionArguments,
    FinancialSummaryArguments,
    ListTransactionsArguments,
)

USER_ID = uuid4()
TIMEZONE = timezone.utc
START_DATETIME = datetime(2026, 8, 1, 9, tzinfo=TIMEZONE)
END_DATETIME = datetime(2026, 8, 31, 23, 59, tzinfo=TIMEZONE)


def test_financial_service_registers_a_validated_transaction_and_returns_contract_data() -> None:
    repository = MagicMock(spec=TransactionRepository)
    transaction = Transaction(
        id=uuid4(),
        user_id=USER_ID,
        type=TransactionType.EXPENSE,
        amount=Decimal("85.00"),
        description="Almoço",
        category="alimentacao",
        occurred_at=START_DATETIME,
    )
    repository.create.return_value = transaction
    arguments = CreateTransactionArguments(
        type="expense",
        amount=Decimal("85.00"),
        description="Almoço",
        category="alimentacao",
        occurred_at=START_DATETIME,
    )

    result = FinancialService(repository).create_transaction(USER_ID, arguments)

    assert result.transaction_id == str(transaction.id)
    assert result.amount == Decimal("85.00")
    assert result.occurred_at == START_DATETIME
    assert result.model_dump(mode="json") == {
        "transaction_id": str(transaction.id),
        "type": "expense",
        "amount": "85.00",
        "description": "Almoço",
        "category": "alimentacao",
        "occurred_at": "2026-08-01T09:00:00Z",
    }
    repository.create.assert_called_once_with(
        user_id=USER_ID,
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("85.00"),
        description="Almoço",
        category="alimentacao",
        occurred_at=START_DATETIME,
    )
    repository.commit.assert_called_once_with()


def test_financial_service_lists_transactions_with_only_the_supported_filters() -> None:
    repository = MagicMock(spec=TransactionRepository)
    repository.list_for_user.return_value = []
    arguments = ListTransactionsArguments(
        start_datetime=datetime(2026, 8, 1, 9, tzinfo=timezone.utc),
        end_datetime=datetime(2026, 8, 31, 20, tzinfo=timezone.utc),
        type="income",
        category="salario",
    )

    result = FinancialService(repository).list_transactions(USER_ID, arguments)

    assert result.items == []
    repository.list_for_user.assert_called_once_with(
        user_id=USER_ID,
        start_datetime=arguments.start_datetime,
        end_datetime=arguments.end_datetime,
        transaction_type=TransactionType.INCOME,
        category="salario",
    )


def test_financial_service_uses_repository_aggregates_and_applies_category_filter() -> None:
    repository = MagicMock(spec=TransactionRepository)
    repository.summarize_for_user.return_value = TransactionSummary(
        income_total=Decimal("1000.00"),
        expense_total=Decimal("85.00"),
        balance=Decimal("915.00"),
    )
    arguments = FinancialSummaryArguments(
        start_datetime=START_DATETIME,
        end_datetime=END_DATETIME,
        category="alimentacao",
    )

    result = FinancialService(repository).summarize_finances(USER_ID, arguments)

    assert result.model_dump(mode="json") == {
        "income_total": "1000.00",
        "expense_total": "85.00",
        "balance": "915.00",
    }
    repository.summarize_for_user.assert_called_once_with(
        user_id=USER_ID,
        start_datetime=START_DATETIME,
        end_datetime=END_DATETIME,
        category="alimentacao",
    )


@pytest.mark.parametrize(
    ("start_datetime", "end_datetime"),
    [
        (datetime(2026, 8, 1), None),
        (START_DATETIME, datetime(2026, 8, 31)),
        (END_DATETIME, START_DATETIME),
    ],
)
def test_financial_service_rejects_invalid_datetime_ranges(
    start_datetime: datetime,
    end_datetime: datetime | None,
) -> None:
    repository = MagicMock(spec=TransactionRepository)
    arguments = ListTransactionsArguments.model_construct(
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        type=None,
        category=None,
    )

    with pytest.raises(ValueError):
        FinancialService(repository).list_transactions(USER_ID, arguments)

    repository.list_for_user.assert_not_called()
