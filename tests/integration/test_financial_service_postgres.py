import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import User
from app.repositories import TransactionRepository
from app.services import FinancialService
from app.tools.schemas import (
    CreateTransactionArguments,
    FinancialSummaryArguments,
    ListTransactionsArguments,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TIMEZONE = timezone(timedelta(hours=-3))
START_DATETIME = datetime(2026, 8, 1, tzinfo=TIMEZONE)
END_DATETIME = datetime(2026, 8, 31, 23, 59, tzinfo=TIMEZONE)


@pytest.mark.integration
def test_financial_service_persists_timezone_aware_transactions_and_summaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    user_id = uuid4()
    session = get_session_factory()()
    try:
        session.add(User(id=user_id, name="Usuário financeiro"))
        service = FinancialService(TransactionRepository(session))
        income = service.create_transaction(
            user_id,
            CreateTransactionArguments(
                type="income",
                amount=Decimal("1000.00"),
                description="Salário",
                category="salario",
                occurred_at=datetime(2026, 8, 5, 9, tzinfo=TIMEZONE),
            ),
        )
        expense = service.create_transaction(
            user_id,
            CreateTransactionArguments(
                type="expense",
                amount=Decimal("85.00"),
                description="Almoço",
                category="alimentacao",
                occurred_at=datetime(2026, 8, 5, 12, tzinfo=TIMEZONE),
            ),
        )
        session.expire_all()

        transactions = service.list_transactions(
            user_id,
            ListTransactionsArguments(start_datetime=START_DATETIME, end_datetime=END_DATETIME),
        )
        total_summary = service.summarize_finances(
            user_id,
            FinancialSummaryArguments(start_datetime=START_DATETIME, end_datetime=END_DATETIME),
        )
        category_summary = service.summarize_finances(
            user_id,
            FinancialSummaryArguments(
                start_datetime=START_DATETIME,
                end_datetime=END_DATETIME,
                category="alimentacao",
            ),
        )

        assert [transaction.transaction_id for transaction in transactions.items] == [
            income.transaction_id,
            expense.transaction_id,
        ]
        assert transactions.items[0].occurred_at == datetime(2026, 8, 5, 12, tzinfo=timezone.utc)
        assert transactions.items[1].occurred_at == datetime(2026, 8, 5, 15, tzinfo=timezone.utc)
        assert total_summary.income_total == Decimal("1000.00")
        assert total_summary.expense_total == Decimal("85.00")
        assert total_summary.balance == Decimal("915.00")
        assert category_summary.income_total == Decimal("0.00")
        assert category_summary.expense_total == Decimal("85.00")
        assert category_summary.balance == Decimal("-85.00")
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == user_id))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
