import json
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models import (
    INTERNAL_USER_ID,
    Conversation,
    Message,
    MessageRole,
    ToolCallStatus,
    User,
)
from app.repositories import (
    ConversationNotFoundError,
    ConversationRepository,
    MessageRepository,
    RepositoryError,
    ToolCallRepository,
    UserRepository,
    sanitize_audit_payload,
    sanitize_tool_arguments,
    sanitize_tool_result,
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


def test_tool_call_repository_sanitizes_payloads_and_persists_auditable_status() -> None:
    session = MagicMock()
    user_id = uuid4()
    conversation_id = uuid4()
    repository = ToolCallRepository(session)

    tool_call = repository.create(
        user_id=user_id,
        conversation_id=conversation_id,
        tool_name="create_transaction",
        arguments={
            "amount": "85.00",
            "api_key": "must-not-persist",
            "nested": {"access_token": "must-not-persist", "category": "alimentacao"},
        },
        status=ToolCallStatus.SUCCESS,
        result={"data": {"transaction_id": "transaction-1"}, "prompt": "must-not-persist"},
        duration_ms=15,
        request_id="request-id",
        failure_classification="permanent",
    )

    assert tool_call.user_id == user_id
    assert tool_call.conversation_id == conversation_id
    assert tool_call.status is ToolCallStatus.SUCCESS
    assert tool_call.duration_ms == 15
    assert tool_call.request_id == "request-id"
    assert tool_call.failure_classification == "permanent"
    assert tool_call.arguments == {"amount": "85.00"}
    assert tool_call.result == {"data": {"transaction_id": "transaction-1"}}
    assert "must-not-persist" not in json.dumps(
        {"arguments": tool_call.arguments, "result": tool_call.result}
    )
    session.add.assert_called_once_with(tool_call)
    session.flush.assert_called_once_with()


@pytest.mark.parametrize("status", list(ToolCallStatus))
def test_tool_call_repository_supports_every_audit_status(status: ToolCallStatus) -> None:
    repository = ToolCallRepository(MagicMock())

    tool_call = repository.create(
        user_id=uuid4(),
        conversation_id=uuid4(),
        tool_name="list_transactions",
        arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
        status=status,
    )

    assert tool_call.status is status


def test_tool_call_repository_lists_records_in_a_stable_order_and_rejects_negative_duration() -> (
    None
):
    session = MagicMock()
    records = MagicMock()
    records.all.return_value = []
    session.scalars.return_value = records
    repository = ToolCallRepository(session)

    assert repository.list_for_conversation(uuid4()) == []
    statement = session.scalars.call_args.args[0]
    assert "tool_calls.conversation_id" in str(statement)
    assert "ORDER BY tool_calls.created_at ASC, tool_calls.id ASC" in str(statement)
    with pytest.raises(ValueError, match="não pode ser negativa"):
        repository.create(
            user_id=uuid4(),
            conversation_id=uuid4(),
            tool_name="list_transactions",
            arguments={},
            status=ToolCallStatus.ATTEMPTED,
            duration_ms=-1,
        )


@pytest.mark.parametrize("failure_classification", ["invalid", "", "unknown"])
def test_tool_call_repository_rejects_invalid_observability_metadata(
    failure_classification: str,
) -> None:
    repository = ToolCallRepository(MagicMock())

    with pytest.raises(ValueError):
        repository.create(
            user_id=uuid4(),
            conversation_id=uuid4(),
            tool_name="list_transactions",
            arguments={},
            status=ToolCallStatus.ATTEMPTED,
            request_id="request-id",
            failure_classification=failure_classification,
        )


def test_audit_payload_sanitizer_removes_sensitive_values_recursively() -> None:
    payload = {
        "password": "must-not-persist",
        "details": [{"refresh_token": "must-not-persist", "value": 1}],
        "safe": True,
    }

    sanitized = sanitize_audit_payload(payload)

    assert sanitized == {"details": [{"value": 1}], "safe": True}


def test_financial_audit_payloads_keep_only_allowed_fields() -> None:
    arguments = sanitize_tool_arguments(
        "create_transaction",
        {
            "type": "expense",
            "amount": "85.00",
            "description": "Almoço privado",
            "category": "alimentacao",
            "occurred_at": "2026-08-13T12:00:00-03:00",
            "token": "must-not-persist",
        },
    )
    transaction_result = sanitize_tool_result(
        "create_transaction",
        {
            "status": "success",
            "result": {
                "data": {
                    "transaction_id": "transaction-1",
                    "type": "expense",
                    "amount": "85.00",
                    "description": "Almoço privado",
                    "category": "alimentacao",
                    "occurred_at": "2026-08-13T15:00:00Z",
                }
            },
        },
    )
    list_result = sanitize_tool_result(
        "list_transactions",
        {"status": "success", "result": {"data": {"items": [{"amount": "85.00"}]}}},
    )
    summary_result = sanitize_tool_result(
        "financial_summary",
        {
            "status": "success",
            "result": {"data": {"income_total": "100.00", "expense_total": "85.00"}},
        },
    )

    assert arguments == {
        "type": "expense",
        "amount": "85.00",
        "category": "alimentacao",
        "occurred_at": "2026-08-13T12:00:00-03:00",
    }
    assert transaction_result == {
        "status": "success",
        "result": {
            "data": {
                "transaction_id": "transaction-1",
                "type": "expense",
                "amount": "85.00",
                "category": "alimentacao",
                "occurred_at": "2026-08-13T15:00:00Z",
            }
        },
    }
    assert list_result == {"status": "success", "result": {"data": {"item_count": 1}}}
    assert summary_result == {
        "status": "success",
        "result": {"data": {"summary_available": True}},
    }


def test_appointment_cancellation_audit_does_not_persist_reference_text_or_result_details() -> None:
    arguments = sanitize_tool_arguments(
        "cancel_appointment",
        {
            "reference_title": "Consulta privada",
            "start_datetime": "2026-08-20T15:00:00-03:00",
            "token": "must-not-persist",
        },
    )
    result = sanitize_tool_result(
        "cancel_appointment",
        {
            "status": "success",
            "result": {
                "data": {
                    "appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
                    "title": "Consulta privada",
                    "start_datetime": "2026-08-20T15:00:00-03:00",
                }
            },
        },
    )

    assert arguments == {}
    assert result == {
        "status": "success",
        "result": {"data": {"appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"}},
    }


def test_appointment_creation_and_listing_audits_keep_only_safe_metadata() -> None:
    creation_arguments = sanitize_tool_arguments(
        "create_appointment",
        {
            "title": "Consulta privada",
            "description": "Detalhe privado",
            "location": "Clínica privada",
            "start_datetime": "2026-08-20T15:00:00-03:00",
            "end_datetime": "2026-08-20T16:00:00-03:00",
        },
    )
    creation_result = sanitize_tool_result(
        "create_appointment",
        {
            "status": "success",
            "result": {
                "data": {
                    "appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
                    "title": "Consulta privada",
                    "start_datetime": "2026-08-20T15:00:00-03:00",
                }
            },
        },
    )
    listing_result = sanitize_tool_result(
        "list_appointments",
        {
            "status": "success",
            "result": {
                "data": {
                    "items": [
                        {"appointment_id": "first", "title": "Consulta privada"},
                        {"appointment_id": "second", "title": "Outra consulta"},
                    ]
                }
            },
        },
    )

    assert creation_arguments == {
        "start_datetime": "2026-08-20T15:00:00-03:00",
        "end_datetime": "2026-08-20T16:00:00-03:00",
    }
    assert creation_result == {
        "status": "success",
        "result": {"data": {"appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"}},
    }
    assert listing_result == {"status": "success", "result": {"data": {"item_count": 2}}}
