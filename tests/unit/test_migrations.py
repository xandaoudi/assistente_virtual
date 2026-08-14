from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INITIAL_REVISION = "20260812_01"
CONVERSATION_MODELS_REVISION = "20260813_01"
TOOL_CALL_AUDIT_REVISION = "20260813_02"
TOOL_CALL_OBSERVABILITY_REVISION = "20260813_03"
TRANSACTIONS_REVISION = "20260814_04"
VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


def test_alembic_uses_project_migrations_directory() -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))

    assert Path(config.get_main_option("script_location")).resolve() == PROJECT_ROOT / "migrations"
    assert config.get_main_option("sqlalchemy.url") == ""


def test_transactions_migration_is_the_current_head() -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)

    assert script.get_current_head() == TRANSACTIONS_REVISION
    assert (
        script.get_revision(TRANSACTIONS_REVISION).down_revision == TOOL_CALL_OBSERVABILITY_REVISION
    )


def test_transactions_migration_generates_upgrade_and_downgrade_sql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    output = StringIO()
    config.output_buffer = output

    command.upgrade(config, "head", sql=True)
    upgrade_sql = output.getvalue()

    assert "CREATE TABLE users" in upgrade_sql
    assert "CREATE TABLE conversations" in upgrade_sql
    assert "CREATE TABLE messages" in upgrade_sql
    assert "CREATE TABLE tool_calls" in upgrade_sql
    assert "request_id" in upgrade_sql
    assert "failure_classification" in upgrade_sql
    assert "CREATE TABLE transactions" in upgrade_sql
    assert "NUMERIC(14, 2)" in upgrade_sql
    assert "ck_transactions_amount_positive" in upgrade_sql
    assert "ck_transactions_category" in upgrade_sql
    assert "ix_transactions_user_id" in upgrade_sql

    output.seek(0)
    output.truncate(0)
    command.downgrade(
        config,
        f"{TRANSACTIONS_REVISION}:{TOOL_CALL_OBSERVABILITY_REVISION}",
        sql=True,
    )
    downgrade_sql = output.getvalue()

    assert "DROP TABLE transactions" in downgrade_sql
