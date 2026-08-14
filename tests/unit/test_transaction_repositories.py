from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models import TransactionType
from app.repositories import TransactionRepository, TransactionSummary

START_DATETIME = datetime(2026, 8, 1, tzinfo=timezone.utc)
END_DATETIME = datetime(2026, 8, 31, tzinfo=timezone.utc)


def test_transaction_repository_creates_a_transaction_for_the_requested_user() -> None:
    session = MagicMock()
    user_id = uuid4()

    transaction = TransactionRepository(session).create(
        user_id=user_id,
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("85.00"),
        description="Almoço",
        category="alimentacao",
        occurred_at=START_DATETIME,
    )

    assert transaction.user_id == user_id
    assert transaction.type is TransactionType.EXPENSE
    assert transaction.amount == Decimal("85.00")
    session.add.assert_called_once_with(transaction)
    session.flush.assert_called_once_with()


def test_transaction_repository_lists_only_requested_user_with_filters_in_stable_order() -> None:
    session = MagicMock()
    records = MagicMock()
    records.all.return_value = []
    session.scalars.return_value = records
    user_id = uuid4()

    result = TransactionRepository(session).list_for_user(
        user_id=user_id,
        start_datetime=START_DATETIME,
        end_datetime=END_DATETIME,
        transaction_type=TransactionType.EXPENSE,
        category="alimentacao",
    )

    assert result == []
    statement = session.scalars.call_args.args[0]
    rendered_statement = str(statement)
    assert "transactions.user_id" in rendered_statement
    assert "transactions.occurred_at >=" in rendered_statement
    assert "transactions.occurred_at <=" in rendered_statement
    assert "transactions.type" in rendered_statement
    assert "transactions.category" in rendered_statement
    assert "ORDER BY transactions.occurred_at ASC, transactions.id ASC" in rendered_statement


def test_transaction_repository_returns_decimal_summary_from_database_aggregates() -> None:
    session = MagicMock()
    session.execute.return_value.one.return_value = (
        Decimal("100.00"),
        Decimal("40.00"),
        Decimal("60.00"),
    )
    user_id = uuid4()

    summary = TransactionRepository(session).summarize_for_user(
        user_id=user_id,
        start_datetime=START_DATETIME,
        end_datetime=END_DATETIME,
        category="alimentacao",
    )

    assert summary == TransactionSummary(
        income_total=Decimal("100.00"),
        expense_total=Decimal("40.00"),
        balance=Decimal("60.00"),
    )
    statement = session.execute.call_args.args[0]
    rendered_statement = str(statement)
    assert "sum(CASE" in rendered_statement
    assert "transactions.user_id" in rendered_statement
    assert "transactions.category" in rendered_statement


def test_transaction_repository_returns_safe_zero_totals_for_no_data() -> None:
    session = MagicMock()
    session.execute.return_value.one.return_value = (Decimal("0.00"),) * 3

    summary = TransactionRepository(session).summarize_for_user(
        user_id=uuid4(),
        start_datetime=START_DATETIME,
    )

    assert summary == TransactionSummary(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"))


@pytest.mark.parametrize(
    ("start_datetime", "end_datetime"),
    [
        (datetime(2026, 8, 1), None),
        (START_DATETIME, datetime(2026, 8, 31)),
        (END_DATETIME, START_DATETIME),
    ],
)
def test_transaction_repository_rejects_invalid_temporal_filters(
    start_datetime: datetime,
    end_datetime: datetime | None,
) -> None:
    repository = TransactionRepository(MagicMock())

    with pytest.raises(ValueError):
        repository.list_for_user(uuid4(), start_datetime, end_datetime)
