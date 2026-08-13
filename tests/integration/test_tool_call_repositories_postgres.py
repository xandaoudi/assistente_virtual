import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import INTERNAL_USER_ID, ToolCallStatus, User
from app.repositories import ConversationRepository, ToolCallRepository, UserRepository

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_tool_call_repository_persists_sanitized_audit_records(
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

    session = get_session_factory()()
    try:
        user = UserRepository(session).get_or_create_internal_user()
        conversation = ConversationRepository(session).create(user.id)
        repository = ToolCallRepository(session)
        repository.create(
            user_id=user.id,
            conversation_id=conversation.id,
            tool_name="list_transactions",
            arguments={"start_datetime": "2026-08-01T00:00:00-03:00", "token": "must-not-persist"},
            status=ToolCallStatus.REJECTED,
            result={"error": {"code": "tool_not_permitted"}, "api_key": "must-not-persist"},
            duration_ms=0,
            request_id="request-id",
            failure_classification="policy",
        )
        repository.commit()
        session.expire_all()

        records = repository.list_for_conversation(conversation.id)

        assert len(records) == 1
        assert records[0].status is ToolCallStatus.REJECTED
        assert records[0].request_id == "request-id"
        assert records[0].failure_classification == "policy"
        assert records[0].arguments == {"start_datetime": "2026-08-01T00:00:00-03:00"}
        assert records[0].result == {"error": {"code": "tool_not_permitted"}}
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
