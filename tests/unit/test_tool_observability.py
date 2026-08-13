from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

from app.tools.observability import ToolMetrics, ToolObservability


def test_tool_observability_logs_correlation_without_sensitive_payloads() -> None:
    logger = MagicMock()
    metrics = ToolMetrics()
    observability = ToolObservability(
        logger=logger,
        metrics=metrics,
        timestamp_factory=lambda: datetime(2026, 8, 13, 12, 0, tzinfo=UTC),
    )
    user_id = uuid4()
    conversation_id = uuid4()
    secret = "api-key=secret token=secret prompt completo"

    observability.log_result(
        request_id="request-id",
        user_id=user_id,
        conversation_id=conversation_id,
        tool_name="financial_summary",
        status="error",
        duration_ms=15,
        failure_classification="transient",
    )

    assert logger.info.call_args.args == ("tool_call_completed",)
    assert logger.info.call_args.kwargs["extra"] == {
        "timestamp": "2026-08-13T12:00:00+00:00",
        "request_id": "request-id",
        "user_id": str(user_id),
        "conversation_id": str(conversation_id),
        "tool_name": "financial_summary",
        "status": "error",
        "duration_ms": 15,
        "attempt": 1,
        "max_attempts": 1,
        "failure_classification": "transient",
    }
    assert secret not in str(logger.mock_calls)
    assert observability.metrics_snapshot() == {
        "tool_calls_total": 1,
        "tool_rejections_total": 0,
        "tool_pending_confirmations_total": 0,
        "tool_failures_total": 1,
        "tool_duration_ms_total": 15,
    }


def test_tool_observability_counts_rejections_pending_confirmations_and_duration() -> None:
    observability = ToolObservability(metrics=ToolMetrics())
    user_id = uuid4()
    conversation_id = uuid4()

    observability.log_result(
        "request-1",
        user_id,
        conversation_id,
        "cancel_appointment",
        "pending_confirmation",
        0,
    )
    observability.log_result(
        "request-2",
        user_id,
        conversation_id,
        "cancel_appointment",
        "rejected",
        4,
        "policy",
    )

    assert observability.metrics_snapshot() == {
        "tool_calls_total": 2,
        "tool_rejections_total": 1,
        "tool_pending_confirmations_total": 1,
        "tool_failures_total": 0,
        "tool_duration_ms_total": 4,
    }
