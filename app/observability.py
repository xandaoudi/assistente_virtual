from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from time import perf_counter
from typing import Literal
from uuid import UUID

from app.llm.base import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMError,
    LLMInvalidResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUsage,
)

FailureClassification = Literal["transient", "permanent", "unexpected"]
TimestampFactory = Callable[[], datetime]
LatencyClock = Callable[[], float]


def classify_llm_failure(error: Exception) -> FailureClassification:
    if isinstance(error, (LLMRateLimitError, LLMTimeoutError, LLMUnavailableError)):
        return "transient"
    if isinstance(
        error,
        (LLMAuthenticationError, LLMConfigurationError, LLMInvalidResponseError, LLMError),
    ):
        return "permanent"
    return "unexpected"


class LLMObservability:
    def __init__(
        self,
        logger: logging.Logger | None = None,
        timestamp_factory: TimestampFactory | None = None,
        latency_clock: LatencyClock | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger("app.llm")
        self._timestamp_factory = timestamp_factory or (lambda: datetime.now(UTC))
        self._latency_clock = latency_clock or perf_counter

    def start_latency_measurement(self) -> float:
        return self._latency_clock()

    def log_success(
        self,
        request_id: str,
        user_id: UUID,
        started_at: float,
        provider: str,
        model: str,
        usage: LLMUsage | None,
        provider_request_id: str | None,
    ) -> None:
        self._logger.info(
            "llm_call_completed",
            extra=self._record(
                request_id=request_id,
                user_id=user_id,
                started_at=started_at,
                provider=provider,
                model=model,
                usage=usage,
                provider_request_id=provider_request_id,
                error=None,
                failure_classification=None,
            ),
        )

    def log_failure(
        self,
        request_id: str,
        user_id: UUID,
        started_at: float,
        provider: str,
        model: str,
        error: Exception,
    ) -> None:
        self._logger.warning(
            "llm_call_failed",
            extra=self._record(
                request_id=request_id,
                user_id=user_id,
                started_at=started_at,
                provider=provider,
                model=model,
                usage=None,
                provider_request_id=None,
                error=error.__class__.__name__,
                failure_classification=classify_llm_failure(error),
            ),
        )

    def _record(
        self,
        request_id: str,
        user_id: UUID,
        started_at: float,
        provider: str,
        model: str,
        usage: LLMUsage | None,
        provider_request_id: str | None,
        error: str | None,
        failure_classification: FailureClassification | None,
    ) -> dict[str, object]:
        return {
            "timestamp": self._timestamp_factory().astimezone(UTC).isoformat(),
            "request_id": request_id,
            "user_id": str(user_id),
            "latency_ms": round((self._latency_clock() - started_at) * 1000, 2),
            "provider": provider,
            "model": model,
            "tool_called": False,
            "attempt": 1,
            "max_attempts": 1,
            "provider_request_id": provider_request_id,
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "total_tokens": usage.total_tokens if usage else None,
            "error": error,
            "failure_classification": failure_classification,
        }
