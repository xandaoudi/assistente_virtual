from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Numeric, Text

from app.database import Base
from app.finance import FINANCIAL_CATEGORIES
from app.models import Transaction, TransactionType, User


def test_transaction_model_is_registered_in_metadata() -> None:
    assert "transactions" in Base.metadata.tables


def test_transaction_model_uses_decimal_amount_and_timezone_aware_dates() -> None:
    assert isinstance(Transaction.__table__.c.amount.type, Numeric)
    assert Transaction.__table__.c.amount.type.precision == 14
    assert Transaction.__table__.c.amount.type.scale == 2
    assert isinstance(Transaction.__table__.c.description.type, Text)
    assert Transaction.__table__.c.occurred_at.type.timezone is True
    assert Transaction.__table__.c.created_at.type.timezone is True


def test_transaction_model_enforces_type_categories_and_positive_amount() -> None:
    constraints = {
        constraint.name: constraint
        for constraint in Transaction.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert {transaction_type.value for transaction_type in TransactionType} == {"income", "expense"}
    assert Transaction.__table__.c.type.type.enums == ["income", "expense"]
    assert "amount > 0" in str(constraints["ck_transactions_amount_positive"].sqltext)
    category_constraint = str(constraints["ck_transactions_category"].sqltext)
    assert all(category in category_constraint for category in FINANCIAL_CATEGORIES)


def test_transaction_model_defines_user_foreign_key_indexes_and_relationship() -> None:
    foreign_keys = [
        constraint
        for constraint in Transaction.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert foreign_keys[0].elements[0].target_fullname == "users.id"
    assert foreign_keys[0].elements[0].ondelete == "CASCADE"
    assert Transaction.__table__.c.user_id.index is True
    assert Transaction.__table__.c.type.index is True
    assert Transaction.__table__.c.category.index is True
    assert Transaction.__table__.c.occurred_at.index is True
    assert Transaction.user.property.mapper.class_ is User
    assert User.transactions.property.mapper.class_ is Transaction
