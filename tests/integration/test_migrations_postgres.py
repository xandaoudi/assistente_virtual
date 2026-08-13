import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_migrations_apply_idempotently_to_postgresql(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))

    try:
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.downgrade(config, "20260813_01")
        command.upgrade(config, "head")

        engine = create_engine(database_url)
        with engine.connect() as connection:
            migration_context = MigrationContext.configure(connection)
            assert migration_context.get_current_revision() == "20260813_03"
        engine.dispose()
    finally:
        dispose_engine()
        get_settings.cache_clear()
