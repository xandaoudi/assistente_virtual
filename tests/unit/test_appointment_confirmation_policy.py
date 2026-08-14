from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest

from app.llm.base import LLMToolCall
from app.tools.policy import (
    PendingConfirmationStore,
    ToolAuthorizationError,
    ToolCallContext,
    ToolConfirmationError,
    ToolPolicy,
    ToolPolicyStatus,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import CancelAppointmentArguments

FIRST_ID = UUID("bb77cff2-579f-4e1b-b16e-a1688c9c4cac")
SECOND_ID = UUID("d179bb4c-86d8-421e-b3ef-015039f3cffe")


def create_policy(clock=lambda: datetime(2026, 8, 20, 12, tzinfo=timezone.utc)) -> ToolPolicy:
    return ToolPolicy(
        registry=ToolRegistry(),
        context_validator=MagicMock(),
        pending_confirmations=PendingConfirmationStore(),
        clock=clock,
    )


def create_context() -> ToolCallContext:
    return ToolCallContext(user_id=uuid4(), conversation_id=uuid4())


def test_policy_requires_a_valid_selected_appointment_before_confirmation() -> None:
    policy = create_policy()
    context = create_context()
    pending = policy.authorize(
        LLMToolCall(
            id="call-1",
            name="cancel_appointment",
            arguments={"reference_title": "Dentista"},
        ),
        context,
        is_ambiguous=True,
        selection_ids=frozenset({FIRST_ID, SECOND_ID}),
        selection_options=(
            {
                "appointment_id": str(FIRST_ID),
                "title": "Dentista",
                "start_datetime": "2026-08-20T15:00:00-03:00",
            },
            {
                "appointment_id": str(SECOND_ID),
                "title": "Dentista",
                "start_datetime": "2026-08-21T15:00:00-03:00",
            },
        ),
    )

    assert pending.status is ToolPolicyStatus.PENDING_CONFIRMATION
    assert pending.pending_confirmation is not None
    with pytest.raises(ToolConfirmationError):
        policy.confirm_decision(
            context,
            "confirmo",
            pending.pending_confirmation.id,
            selection_id=uuid4(),
        )
    assert policy.pending_confirmation(context) == pending.pending_confirmation
    with pytest.raises(ToolConfirmationError):
        policy.confirm_decision(
            context,
            "confirmo",
            pending.pending_confirmation.id,
            selection_id=SECOND_ID,
            selected_arguments=CancelAppointmentArguments(appointment_id=FIRST_ID),
        )
    assert policy.pending_confirmation(context) == pending.pending_confirmation

    selected = policy.confirm_decision(
        context,
        "confirmar",
        pending.pending_confirmation.id,
        selection_id=SECOND_ID,
        selected_arguments=CancelAppointmentArguments(appointment_id=SECOND_ID),
    )

    assert selected.status is ToolPolicyStatus.AUTHORIZED
    assert selected.tool_call.arguments.appointment_id == SECOND_ID
    assert policy.pending_confirmation(context) is None


def test_policy_rejects_expired_or_cross_user_confirmation_without_authorizing_a_tool() -> None:
    current_time = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
    policy = create_policy(lambda: current_time)
    context = create_context()
    pending = policy.authorize(
        LLMToolCall(
            id="call-1",
            name="cancel_appointment",
            arguments={"reference_title": "Dentista"},
        ),
        context,
        is_ambiguous=True,
        selection_ids=frozenset({FIRST_ID}),
    )

    current_time += timedelta(minutes=11)
    with pytest.raises(ToolConfirmationError):
        policy.confirm(context, "confirmo", pending.pending_confirmation.id, FIRST_ID)

    new_pending = policy.authorize(
        LLMToolCall(
            id="call-2",
            name="cancel_appointment",
            arguments={"reference_title": "Dentista"},
        ),
        context,
        is_ambiguous=True,
        selection_ids=frozenset({FIRST_ID}),
    )
    other_user_context = ToolCallContext(user_id=uuid4(), conversation_id=context.conversation_id)
    with pytest.raises(ToolAuthorizationError):
        policy.confirm(
            other_user_context,
            "confirmo",
            new_pending.pending_confirmation.id,
            FIRST_ID,
        )
