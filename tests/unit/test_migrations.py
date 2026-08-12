from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INITIAL_REVISION = "20260812_01"


def test_alembic_uses_project_migrations_directory() -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))

    assert Path(config.get_main_option("script_location")).resolve() == PROJECT_ROOT / "migrations"
    assert config.get_main_option("sqlalchemy.url") == ""


def test_initial_migration_is_the_current_head() -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)

    assert script.get_current_head() == INITIAL_REVISION
