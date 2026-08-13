from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models import INTERNAL_USER_ID, Conversation, Message, MessageRole, User
from app.repositories import (
    ConversationNotFoundError,
    ConversationRepository,
    MessageRepository,
    RepositoryError,
    UserRepository,
)


def test_user_repository_creates_the_deterministic_internal_user() -> None:
    session = MagicMock()
    session.get.return_value = None
    repository = UserRepository(session, timezone="Europe/Lisbon")

    user = repository.get_or_create_internal_user()

    assert user.id == INTERNAL_USER_ID
    assert user.timezone == "Europe/Lisbon"
    session.get.assert_called_once_with(User, INTERNAL_USER_ID)
    session.add.assert_called_once_with(user)
    session.flush.assert_called_once_with()


def test_user_repository_returns_existing_internal_user() -> None:
    session = MagicMock()
    user = User(id=INTERNAL_USER_ID, name="Usuário interno")
    session.get.return_value = user

    result = UserRepository(session).get_or_create_internal_user()

    assert result is user
    session.add.assert_not_called()
    session.flush.assert_not_called()


def test_conversation_repository_creates_a_conversation_for_user() -> None:
    session = MagicMock()
    user_id = uuid4()

    conversation = ConversationRepository(session).create(user_id)

    assert conversation.user_id == user_id
    session.add.assert_called_once_with(conversation)
    session.flush.assert_called_once_with()


def test_conversation_repository_returns_only_conversations_for_the_requested_user() -> None:
    session = MagicMock()
    conversation = Conversation(user_id=uuid4())
    result = MagicMock()
    result.one_or_none.return_value = conversation
    session.scalars.return_value = result
    repository = ConversationRepository(session)

    returned_conversation = repository.get_for_user(conversation.id, conversation.user_id)

    assert returned_conversation is conversation
    statement = session.scalars.call_args.args[0]
    assert "conversations.id" in str(statement)
    assert "conversations.user_id" in str(statement)


def test_conversation_repository_distinguishes_a_missing_conversation() -> None:
    session = MagicMock()
    session.scalars.return_value.one_or_none.return_value = None

    with pytest.raises(ConversationNotFoundError, match="não foi encontrada"):
        ConversationRepository(session).get_for_user(uuid4(), uuid4())


def test_message_repository_creates_messages_and_returns_recent_messages_in_order() -> None:
    session = MagicMock()
    conversation_id = uuid4()
    newest = Message(conversation_id=conversation_id, role=MessageRole.ASSISTANT, content="Três")
    middle = Message(conversation_id=conversation_id, role=MessageRole.USER, content="Dois")
    result = MagicMock()
    result.all.return_value = [newest, middle]
    session.scalars.return_value = result
    repository = MessageRepository(session, context_message_limit=2)

    created_message = repository.create(conversation_id, MessageRole.USER, "Um")
    messages = repository.list_recent(conversation_id)

    assert created_message.conversation_id == conversation_id
    assert created_message.role == MessageRole.USER
    assert messages == [middle, newest]
    statement = session.scalars.call_args.args[0]
    assert "ORDER BY messages.created_at DESC, messages.id DESC" in str(statement)
    assert statement._limit_clause.value == 2
    assert session.flush.call_count == 1


@pytest.mark.parametrize("limit", [0, -1])
def test_message_repository_rejects_invalid_context_limits(limit: int) -> None:
    with pytest.raises(ValueError, match="maior que zero"):
        MessageRepository(MagicMock(), context_message_limit=limit)


def test_message_repository_rejects_invalid_per_call_context_limit() -> None:
    with pytest.raises(ValueError, match="maior que zero"):
        MessageRepository(MagicMock()).list_recent(uuid4(), limit=0)


def test_repository_commit_rolls_back_when_persistence_fails() -> None:
    session = MagicMock()
    session.commit.side_effect = SQLAlchemyError("failure")
    repository = UserRepository(session)

    with pytest.raises(RepositoryError, match="persistir"):
        repository.commit()

    session.rollback.assert_called_once_with()
