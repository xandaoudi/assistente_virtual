from unittest.mock import MagicMock

import pytest

import app.database as database
from app.config import get_settings

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


@pytest.fixture(autouse=True)
def clear_database_caches() -> None:
    database.get_session_factory.cache_clear()
    database.get_engine.cache_clear()
    get_settings.cache_clear()
    yield
    database.get_session_factory.cache_clear()
    if database.get_engine.cache_info().currsize:
        database.get_engine().dispose()
    database.get_engine.cache_clear()
    get_settings.cache_clear()


def test_engine_uses_postgresql_and_configured_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)

    engine = database.get_engine()

    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.pool.size() == database.DB_POOL_SIZE
    assert engine.pool._max_overflow == database.DB_MAX_OVERFLOW
    assert engine.pool._timeout == database.DB_POOL_TIMEOUT_SECONDS
    assert engine.pool._recycle == database.DB_POOL_RECYCLE_SECONDS
    assert engine.pool._pre_ping is True


def test_db_session_closes_after_success(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    factory = MagicMock(return_value=session)
    monkeypatch.setattr(database, "get_session_factory", lambda: factory)

    dependency = database.get_db_session()

    assert next(dependency) is session
    with pytest.raises(StopIteration):
        next(dependency)

    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()
    session.close.assert_called_once_with()


def test_db_session_rolls_back_and_closes_after_error(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    factory = MagicMock(return_value=session)
    monkeypatch.setattr(database, "get_session_factory", lambda: factory)

    dependency = database.get_db_session()
    next(dependency)

    with pytest.raises(RuntimeError, match="failure"):
        dependency.throw(RuntimeError("failure"))

    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()


def test_database_connection_executes_select_one(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = MagicMock()
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr(database, "get_engine", lambda: engine)

    database.check_database_connection()

    statement = connection.execute.call_args.args[0]
    assert str(statement) == "SELECT 1"
    engine.connect.assert_called_once_with()


def test_dispose_engine_does_not_create_an_unused_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    get_engine = MagicMock()
    get_engine.cache_info.return_value.currsize = 0
    monkeypatch.setattr(database, "get_engine", get_engine)

    database.dispose_engine()

    get_engine.assert_not_called()
