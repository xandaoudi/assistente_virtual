from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.llm.base import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMInvalidResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUsage,
)
from app.observability import LLMObservability, classify_llm_failure


@pytest.mark.parametrize(
    ("error", "classification"),
    [
        (LLMRateLimitError(), "transient"),
        (LLMTimeoutError(), "transient"),
        (LLMUnavailableError(), "transient"),
        (LLMAuthenticationError(), "permanent"),
        (LLMConfigurationError(), "permanent"),
        (LLMInvalidResponseError(), "permanent"),
        (RuntimeError(), "unexpected"),
    ],
)
def test_classify_llm_failure(error: Exception, classification: str) -> None:
    assert classify_llm_failure(error) == classification


def test_observability_logs_safe_structured_success_fields() -> None:
    logger = MagicMock()
    values = iter([10.0, 10.125])
    observability = LLMObservability(
        logger=logger,
        timestamp_factory=lambda: datetime(2026, 8, 13, 12, 0, tzinfo=UTC),
        latency_clock=lambda: next(values),
    )
    user_id = uuid4()

    started_at = observability.start_latency_measurement()
    observability.log_success(
        request_id="request-id",
        user_id=user_id,
        started_at=started_at,
        provider="gemini",
        model="gemini-test",
        usage=LLMUsage(input_tokens=2, output_tokens=3, total_tokens=5),
        provider_request_id="provider-id",
    )

    assert logger.info.call_args.args == ("llm_call_completed",)
    assert logger.info.call_args.kwargs["extra"] == {
        "timestamp": "2026-08-13T12:00:00+00:00",
        "request_id": "request-id",
        "user_id": str(user_id),
        "latency_ms": 125.0,
        "provider": "gemini",
        "model": "gemini-test",
        "tool_called": False,
        "attempt": 1,
        "max_attempts": 1,
        "provider_request_id": "provider-id",
        "input_tokens": 2,
        "output_tokens": 3,
        "total_tokens": 5,
        "error": None,
        "failure_classification": None,
    }


def test_observability_does_not_log_sensitive_error_content() -> None:
    logger = MagicMock()
    observability = LLMObservability(
        logger=logger,
        timestamp_factory=lambda: datetime(2026, 8, 13, 12, 0, tzinfo=UTC),
        latency_clock=lambda: 1.0,
    )
    secret = "api-key=secret-value Bearer token-value prompt completo"

    observability.log_failure(
        request_id="request-id",
        user_id=uuid4(),
        started_at=1.0,
        provider="gemini",
        model="gemini-test",
        error=LLMUnavailableError(secret),
    )

    record = logger.warning.call_args.kwargs["extra"]
    assert record["error"] == "LLMUnavailableError"
    assert record["failure_classification"] == "transient"
    assert secret not in str(logger.mock_calls)
