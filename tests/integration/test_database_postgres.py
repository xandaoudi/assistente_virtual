import os

import pytest

from app.config import get_settings
from app.database import check_database_connection, dispose_engine, get_engine, get_session_factory


@pytest.mark.integration
def test_database_connection_against_postgresql(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)

    try:
        check_database_connection()
    finally:
        dispose_engine()
        get_settings.cache_clear()
