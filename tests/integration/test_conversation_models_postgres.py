import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import Conversation, Message, MessageRole, User

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_conversation_models_persist_and_enforce_constraints(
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
        user = User(name="Usuário de teste")
        conversation = Conversation(user=user)
        message = Message(conversation=conversation, role=MessageRole.USER, content="Olá")
        session.add(message)
        session.flush()

        assert user.created_at.tzinfo is not None
        assert conversation.created_at.tzinfo is not None
        assert conversation.updated_at.tzinfo is not None
        assert message.created_at.tzinfo is not None
        assert conversation.messages == [message]

        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.execute(
                    text(
                        "INSERT INTO messages (id, conversation_id, role, content) "
                        "VALUES (:id, :conversation_id, :role, :content)"
                    ),
                    {
                        "id": uuid4(),
                        "conversation_id": conversation.id,
                        "role": "invalid",
                        "content": "Mensagem inválida",
                    },
                )

        with pytest.raises(IntegrityError):
            with session.begin_nested():
                session.execute(
                    text("INSERT INTO conversations (id, user_id) VALUES (:id, :user_id)"),
                    {"id": uuid4(), "user_id": uuid4()},
                )
    finally:
        session.rollback()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
