from sqlalchemy import JSON, CheckConstraint, ForeignKeyConstraint, Integer, Text

from app.database import Base
from app.models import (
    INTERNAL_USER_ID,
    Conversation,
    Message,
    MessageRole,
    ToolCall,
    ToolCallStatus,
    User,
)


def test_conversation_models_are_registered_in_metadata() -> None:
    assert {"users", "conversations", "messages", "tool_calls"}.issubset(Base.metadata.tables)


def test_internal_user_identifier_is_deterministic() -> None:
    assert str(INTERNAL_USER_ID) == "539cfd51-c12f-5956-a469-3fc800724701"


def test_message_role_values_are_limited_to_the_specification() -> None:
    assert {role.value for role in MessageRole} == {"user", "assistant", "tool", "system"}
    constraints = [
        constraint
        for constraint in Message.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]

    assert len(constraints) == 1
    assert constraints[0].name == "message_role"


def test_models_define_foreign_keys_indexes_and_text_content() -> None:
    conversation_foreign_keys = [
        constraint
        for constraint in Conversation.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]
    message_foreign_keys = [
        constraint
        for constraint in Message.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert conversation_foreign_keys[0].elements[0].target_fullname == "users.id"
    assert message_foreign_keys[0].elements[0].target_fullname == "conversations.id"
    assert Conversation.__table__.c.user_id.index is True
    assert Message.__table__.c.conversation_id.index is True
    assert isinstance(Message.__table__.c.content.type, Text)


def test_models_store_timestamps_with_timezone() -> None:
    timestamp_columns = [
        User.__table__.c.created_at,
        Conversation.__table__.c.created_at,
        Conversation.__table__.c.updated_at,
        Message.__table__.c.created_at,
        ToolCall.__table__.c.created_at,
    ]

    assert all(column.type.timezone is True for column in timestamp_columns)


def test_tool_call_model_defines_auditable_fields_foreign_keys_and_indexes() -> None:
    foreign_keys = [
        constraint
        for constraint in ToolCall.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert {foreign_key.elements[0].target_fullname for foreign_key in foreign_keys} == {
        "users.id",
        "conversations.id",
    }
    assert {status.value for status in ToolCallStatus} == {
        "attempted",
        "success",
        "error",
        "rejected",
        "pending_confirmation",
    }
    assert ToolCall.__table__.c.user_id.index is True
    assert ToolCall.__table__.c.conversation_id.index is True
    assert ToolCall.__table__.c.tool_name.index is True
    assert ToolCall.__table__.c.request_id.index is True
    assert isinstance(ToolCall.__table__.c.arguments.type, JSON)
    assert isinstance(ToolCall.__table__.c.result.type, JSON)
    assert isinstance(ToolCall.__table__.c.duration_ms.type, Integer)
    assert ToolCall.__table__.c.failure_classification.nullable is True
