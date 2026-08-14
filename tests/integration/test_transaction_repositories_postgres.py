import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import TransactionType, User
from app.repositories import TransactionRepository

PROJECT_ROOT = Path(__file__).resolve().parents[2]
START_DATETIME = datetime(2026, 8, 1, tzinfo=timezone.utc)
EXPENSE_DATETIME = datetime(2026, 8, 2, tzinfo=timezone.utc)
END_DATETIME = datetime(2026, 8, 31, tzinfo=timezone.utc)


@pytest.mark.integration
def test_transaction_repository_isolates_users_and_aggregates_decimal_values(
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

    user_ids = (uuid4(), uuid4())
    session = get_session_factory()()
    try:
        session.add_all(
            [User(id=user_id, name=f"Usuário {index}") for index, user_id in enumerate(user_ids)]
        )
        repository = TransactionRepository(session)
        for amount, description, occurred_at in (
            (Decimal("40.00"), "Almoço", EXPENSE_DATETIME),
            (Decimal("100.00"), "Salário", START_DATETIME),
        ):
            repository.create(
                user_id=user_ids[0],
                transaction_type=(
                    TransactionType.EXPENSE if description == "Almoço" else TransactionType.INCOME
                ),
                amount=amount,
                description=description,
                category="alimentacao" if description == "Almoço" else "salario",
                occurred_at=occurred_at,
            )
        repository.create(
            user_id=user_ids[1],
            transaction_type=TransactionType.EXPENSE,
            amount=Decimal("999.00"),
            description="Outro usuário",
            category="alimentacao",
            occurred_at=START_DATETIME,
        )
        repository.commit()
        session.expire_all()

        transactions = repository.list_for_user(user_ids[0], START_DATETIME, END_DATETIME)
        expenses = repository.list_for_user(
            user_ids[0],
            START_DATETIME,
            END_DATETIME,
            transaction_type=TransactionType.EXPENSE,
            category="alimentacao",
        )
        summary = repository.summarize_for_user(user_ids[0], START_DATETIME, END_DATETIME)
        empty_summary = repository.summarize_for_user(user_ids[0], END_DATETIME)

        assert [transaction.amount for transaction in transactions] == [
            Decimal("100.00"),
            Decimal("40.00"),
        ]
        assert [transaction.amount for transaction in expenses] == [Decimal("40.00")]
        assert summary.income_total == Decimal("100.00")
        assert summary.expense_total == Decimal("40.00")
        assert summary.balance == Decimal("60.00")
        assert empty_summary.income_total == Decimal("0.00")
        assert empty_summary.expense_total == Decimal("0.00")
        assert empty_summary.balance == Decimal("0.00")
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id.in_(user_ids)))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
