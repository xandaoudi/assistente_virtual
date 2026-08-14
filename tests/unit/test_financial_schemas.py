from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.tools.schemas import (
    FINANCIAL_CATEGORIES,
    CreateTransactionArguments,
    FinancialSummaryArguments,
    FinancialSummaryResult,
    ListTransactionsArguments,
    TransactionData,
)


def test_transaction_contract_normalizes_allowed_category_and_preserves_decimal() -> None:
    transaction = CreateTransactionArguments(
        type="expense",
        amount="85.00",
        description="  Almoço  ",
        category="ALIMENTACAO",
        occurred_at="2026-08-14T12:00:00-03:00",
    )

    assert transaction.description == "Almoço"
    assert transaction.category == "alimentacao"
    assert transaction.amount == Decimal("85.00")
    assert transaction.occurred_at.tzinfo is not None


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CreateTransactionArguments(
            type="expense",
            amount=85.0,
            description="Almoço",
            category="alimentacao",
            occurred_at="2026-08-14T12:00:00-03:00",
        ),
        lambda: CreateTransactionArguments(
            type="expense",
            amount="85.00",
            description="   ",
            category="alimentacao",
            occurred_at="2026-08-14T12:00:00-03:00",
        ),
        lambda: CreateTransactionArguments(
            type="expense",
            amount="85.00",
            description="Almoço",
            category="invalida",
            occurred_at="2026-08-14T12:00:00-03:00",
        ),
        lambda: CreateTransactionArguments(
            type="expense",
            amount="85.00",
            description="Almoço",
            category="alimentacao",
            occurred_at=datetime(2026, 8, 14, 12, 0),
        ),
    ],
)
def test_transaction_contract_rejects_invalid_input(factory: object) -> None:
    with pytest.raises(ValidationError):
        factory()


def test_transaction_result_rejects_float_and_keeps_aware_datetime() -> None:
    transaction = TransactionData(
        transaction_id="transaction-1",
        type="income",
        amount=Decimal("5000.00"),
        description="Salário",
        category="salario",
        occurred_at=datetime(2026, 8, 14, 9, 0, tzinfo=timezone.utc),
    )

    assert transaction.amount == Decimal("5000.00")
    with pytest.raises(ValidationError):
        TransactionData(
            transaction_id="transaction-1",
            type="income",
            amount=5000.0,
            description="Salário",
            category="salario",
            occurred_at=datetime(2026, 8, 14, 9, 0, tzinfo=timezone.utc),
        )


@pytest.mark.parametrize("arguments_model", [ListTransactionsArguments, FinancialSummaryArguments])
def test_financial_query_contracts_require_an_aware_ordered_range(
    arguments_model: type[ListTransactionsArguments] | type[FinancialSummaryArguments],
) -> None:
    with pytest.raises(ValidationError):
        arguments_model(start_datetime="2026-08-14T00:00:00")
    with pytest.raises(ValidationError):
        arguments_model(
            start_datetime="2026-08-15T00:00:00-03:00",
            end_datetime="2026-08-14T00:00:00-03:00",
        )


def test_financial_summary_uses_decimal_and_the_specification_categories() -> None:
    summary = FinancialSummaryResult(
        income_total="100.00",
        expense_total="85.00",
        balance="15.00",
    )

    assert summary.model_dump(mode="json") == {
        "income_total": "100.00",
        "expense_total": "85.00",
        "balance": "15.00",
    }
    assert "salario" in FINANCIAL_CATEGORIES
    with pytest.raises(ValidationError):
        FinancialSummaryResult(income_total=100.0, expense_total="85.00", balance="15.00")
