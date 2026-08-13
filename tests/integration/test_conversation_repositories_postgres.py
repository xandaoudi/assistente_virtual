import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.models import INTERNAL_USER_ID, MessageRole, User
from app.repositories import (
    ConversationNotFoundError,
    ConversationRepository,
    MessageRepository,
    UserRepository,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_conversation_repositories_persist_and_load_limited_history(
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
    monkeypatch.setenv("CONVERSATION_CONTEXT_MESSAGE_LIMIT", "2")
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    session = get_session_factory()()
    try:
        user_repository = UserRepository(session)
        user = user_repository.get_or_create_internal_user()
        conversation_repository = ConversationRepository(session)
        conversation = conversation_repository.create(user.id)
        message_repository = MessageRepository(
            session,
            context_message_limit=get_settings().conversation_context_message_limit,
        )
        first_message = message_repository.create(conversation.id, MessageRole.USER, "Primeira")
        first_message.id = UUID(int=1)
        second_message = message_repository.create(
            conversation.id, MessageRole.ASSISTANT, "Segunda"
        )
        second_message.id = UUID(int=2)
        third_message = message_repository.create(conversation.id, MessageRole.USER, "Terceira")
        third_message.id = UUID(int=3)
        message_repository.commit()

        assert user.id == INTERNAL_USER_ID
        assert user_repository.get_or_create_internal_user() is user
        assert conversation_repository.get_for_user(conversation.id, user.id) is conversation
        assert [message.content for message in message_repository.list_recent(conversation.id)] == [
            "Segunda",
            "Terceira",
        ]

        with pytest.raises(ConversationNotFoundError):
            conversation_repository.get_for_user(conversation.id, uuid4())
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()
