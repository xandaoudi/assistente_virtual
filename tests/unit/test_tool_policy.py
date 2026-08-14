from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.llm.base import LLMToolCall
from app.repositories import ConversationNotFoundError
from app.tools.policy import (
    PUBLIC_TOOL_POLICY_ERROR,
    ConversationContextValidator,
    PendingConfirmationStore,
    ToolArgumentsValidationError,
    ToolAuthorizationError,
    ToolCallContext,
    ToolConfirmationError,
    ToolPolicy,
    ToolPolicyClass,
    ToolPolicyStatus,
    ToolRejectedError,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import ListTransactionsArguments


def create_context() -> ToolCallContext:
    return ToolCallContext(user_id=uuid4(), conversation_id=uuid4())


def create_policy(context_validator: MagicMock | None = None) -> tuple[ToolPolicy, MagicMock]:
    validator = context_validator or MagicMock()
    policy = ToolPolicy(
        registry=ToolRegistry(),
        context_validator=validator,
        pending_confirmations=PendingConfirmationStore(),
        clock=lambda: datetime(2026, 8, 13, 12, 0, tzinfo=timezone.utc),
    )
    return policy, validator


def test_policy_validates_context_and_arguments_before_authorizing_an_allowed_tool() -> None:
    policy, validator = create_policy()
    context = create_context()
    call = LLMToolCall(
        id="call-1",
        name="list_transactions",
        arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
    )

    decision = policy.authorize(call, context)

    assert decision.status is ToolPolicyStatus.AUTHORIZED
    assert decision.can_execute is True
    assert isinstance(decision.tool_call.arguments, ListTransactionsArguments)
    validator.validate.assert_called_once_with(context)


def test_policy_rejects_invalid_arguments_without_exposing_them() -> None:
    policy, _ = create_policy()
    context = create_context()
    call = LLMToolCall(
        id="call-1",
        name="create_transaction",
        arguments={"amount": "secret-value"},
    )

    with pytest.raises(ToolArgumentsValidationError) as captured_error:
        policy.authorize(call, context)

    assert str(captured_error.value) == PUBLIC_TOOL_POLICY_ERROR
    assert "secret-value" not in str(captured_error.value)


def test_policy_classifies_and_rejects_tools_outside_the_allowlist() -> None:
    policy, _ = create_policy()
    context = create_context()
    call = LLMToolCall(id="call-1", name="execute_shell", arguments={"command": "whoami"})

    assert policy.classify("list_transactions") is ToolPolicyClass.NO_CONFIRMATION
    assert policy.classify("cancel_reminder") is ToolPolicyClass.AMBIGUOUS
    assert policy.classify("execute_shell") is ToolPolicyClass.PROHIBITED
    with pytest.raises(ToolRejectedError) as captured_error:
        policy.authorize(call, context)
    assert str(captured_error.value) == PUBLIC_TOOL_POLICY_ERROR


def test_ambiguous_operations_remain_pending_until_an_explicit_user_confirmation() -> None:
    policy, validator = create_policy()
    context = create_context()
    call = LLMToolCall(
        id="call-1",
        name="cancel_appointment",
        arguments={"appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"},
    )

    decision = policy.authorize(call, context, is_ambiguous=True)

    assert decision.status is ToolPolicyStatus.PENDING_CONFIRMATION
    assert decision.can_execute is False
    assert decision.pending_confirmation is not None
    assert policy.pending_confirmation(context) == decision.pending_confirmation
    with pytest.raises(ToolConfirmationError):
        policy.confirm(context, "sim")
    with pytest.raises(ToolConfirmationError):
        policy.authorize(
            LLMToolCall(
                id="call-2",
                name="create_reminder",
                arguments={"title": "Ligar", "scheduled_at": "2026-08-14T09:00:00-03:00"},
            ),
            context,
        )

    confirmed_call = policy.confirm(context, "confirmo")

    assert confirmed_call == decision.tool_call
    assert policy.pending_confirmation(context) is None
    assert validator.validate.call_count == 6


def test_ambiguous_operation_without_ambiguity_is_authorized() -> None:
    policy, _ = create_policy()
    decision = policy.authorize(
        LLMToolCall(
            id="call-1",
            name="mark_bill_as_paid",
            arguments={"bill_id": "bill-1", "paid_at": "2026-08-13T12:00:00-03:00"},
        ),
        create_context(),
    )

    assert decision.status is ToolPolicyStatus.AUTHORIZED


def test_conversation_context_validator_rejects_a_conversation_outside_the_user_context() -> None:
    repository = MagicMock()
    repository.get_for_user.side_effect = ConversationNotFoundError("internal detail")
    validator = ConversationContextValidator(repository)
    context = create_context()

    with pytest.raises(ToolAuthorizationError) as captured_error:
        validator.validate(context)

    assert str(captured_error.value) == PUBLIC_TOOL_POLICY_ERROR
    repository.get_for_user.assert_called_once_with(context.conversation_id, context.user_id)
