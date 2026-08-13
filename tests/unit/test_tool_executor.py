from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.llm.base import LLMToolCall, LLMToolResult
from app.tools.executor import (
    PUBLIC_TOOL_EXECUTION_ERROR,
    ToolExecutionRejectedError,
    ToolExecutionStatus,
    ToolExecutor,
    ToolExecutorConfigurationError,
    ToolFailureClassification,
    ToolPermanentError,
    ToolTransientError,
)
from app.tools.observability import ToolMetrics, ToolObservability
from app.tools.policy import (
    PendingConfirmationStore,
    ToolCallContext,
    ToolPolicy,
    ToolPolicyDecision,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import FinancialSummaryResult


def create_context() -> ToolCallContext:
    return ToolCallContext(user_id=uuid4(), conversation_id=uuid4())


def create_authorized_decision() -> ToolPolicyDecision:
    policy = ToolPolicy(
        registry=ToolRegistry(),
        context_validator=MagicMock(),
        pending_confirmations=PendingConfirmationStore(),
    )
    return policy.authorize(
        LLMToolCall(
            id="call-1",
            name="financial_summary",
            arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
        ),
        create_context(),
    )


async def test_executor_runs_a_validated_tool_once_and_returns_llm_ready_json() -> None:
    handler = MagicMock(
        return_value=FinancialSummaryResult(
            income_total="100.00",
            expense_total="85.00",
            balance="15.00",
        )
    )
    executor = ToolExecutor(
        registry=ToolRegistry(),
        handlers={"financial_summary": handler},
        latency_clock=iter([10.0, 10.123]).__next__,
    )

    result = await executor.execute(create_authorized_decision())

    assert result.status is ToolExecutionStatus.SUCCESS
    assert result.data == {"income_total": "100.00", "expense_total": "85.00", "balance": "15.00"}
    assert result.duration_ms == 123
    assert result.attempt == 1
    assert result.to_llm_result() == LLMToolResult(
        status="success",
        result={"data": result.data},
    )
    handler.assert_called_once()


async def test_executor_propagates_request_id_to_safe_tool_observability() -> None:
    logger = MagicMock()
    observability = ToolObservability(logger=logger, metrics=ToolMetrics())
    executor = ToolExecutor(
        registry=ToolRegistry(),
        handlers={
            "financial_summary": MagicMock(
                return_value=FinancialSummaryResult(
                    income_total="100.00",
                    expense_total="85.00",
                    balance="15.00",
                )
            )
        },
        observability=observability,
    )
    decision = create_authorized_decision()

    await executor.execute(decision, request_id="request-id")

    record = logger.info.call_args.kwargs["extra"]
    assert record["request_id"] == "request-id"
    assert record["user_id"] == str(decision.tool_call.context.user_id)
    assert record["conversation_id"] == str(decision.tool_call.context.conversation_id)
    assert "start_datetime" not in str(record)


async def test_executor_rejects_decisions_that_did_not_pass_authorization_without_execution() -> (
    None
):
    handler = MagicMock()
    executor = ToolExecutor(ToolRegistry(), {"financial_summary": handler})
    pending_policy = ToolPolicy(
        registry=ToolRegistry(),
        context_validator=MagicMock(),
        pending_confirmations=PendingConfirmationStore(),
    )
    pending_decision = pending_policy.authorize(
        LLMToolCall(
            id="call-1",
            name="mark_bill_as_paid",
            arguments={"bill_id": "bill-1", "paid_at": "2026-08-13T12:00:00-03:00"},
        ),
        create_context(),
        is_ambiguous=True,
    )

    result = await executor.execute(pending_decision)

    assert result.status is ToolExecutionStatus.REJECTED
    assert result.failure_classification is ToolFailureClassification.POLICY
    handler.assert_not_called()
    with pytest.raises(ToolExecutionRejectedError) as captured_error:
        await executor.execute(
            LLMToolCall(id="call-1", name="financial_summary", arguments={"value": 1})
        )
    assert str(captured_error.value) == PUBLIC_TOOL_EXECUTION_ERROR


@pytest.mark.parametrize(
    ("error", "classification", "code"),
    [
        (
            ToolTransientError("dependency_unavailable"),
            ToolFailureClassification.TRANSIENT,
            "dependency_unavailable",
        ),
        (
            ToolPermanentError("record_not_found"),
            ToolFailureClassification.PERMANENT,
            "record_not_found",
        ),
        (
            RuntimeError("secret internal detail"),
            ToolFailureClassification.INTERNAL,
            "tool_execution_failed",
        ),
    ],
)
async def test_executor_returns_safe_errors_without_retrying(
    error: Exception,
    classification: ToolFailureClassification,
    code: str,
) -> None:
    handler = MagicMock(side_effect=error)
    executor = ToolExecutor(ToolRegistry(), {"financial_summary": handler})

    result = await executor.execute(create_authorized_decision())

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == code
    assert result.failure_classification is classification
    assert result.attempt == 1
    assert "secret internal detail" not in str(result.model_dump())
    handler.assert_called_once()


async def test_executor_rejects_unknown_handlers_and_invalid_handler_results() -> None:
    with pytest.raises(ToolExecutorConfigurationError):
        ToolExecutor(ToolRegistry(), {"execute_shell": MagicMock()})

    handler = MagicMock(return_value={"unexpected": "value"})
    executor = ToolExecutor(ToolRegistry(), {"financial_summary": handler})

    result = await executor.execute(create_authorized_decision())

    assert result.status is ToolExecutionStatus.ERROR
    assert result.error_code == "invalid_tool_result"
    assert result.failure_classification is ToolFailureClassification.INTERNAL
    handler.assert_called_once()
