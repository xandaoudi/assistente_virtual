from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID

TimestampFactory = Callable[[], datetime]


class ToolMetrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self._tool_calls_total = 0
        self._tool_rejections_total = 0
        self._tool_pending_confirmations_total = 0
        self._tool_failures_total = 0
        self._tool_duration_ms_total = 0

    def record(self, status: str, duration_ms: int) -> None:
        with self._lock:
            self._tool_calls_total += 1
            self._tool_duration_ms_total += duration_ms
            if status == "rejected":
                self._tool_rejections_total += 1
            if status == "pending_confirmation":
                self._tool_pending_confirmations_total += 1
            if status == "error":
                self._tool_failures_total += 1

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "tool_calls_total": self._tool_calls_total,
                "tool_rejections_total": self._tool_rejections_total,
                "tool_pending_confirmations_total": self._tool_pending_confirmations_total,
                "tool_failures_total": self._tool_failures_total,
                "tool_duration_ms_total": self._tool_duration_ms_total,
            }


class ToolObservability:
    def __init__(
        self,
        logger: logging.Logger | None = None,
        timestamp_factory: TimestampFactory | None = None,
        metrics: ToolMetrics | None = None,
    ) -> None:
        self._logger = logger or logging.getLogger("app.tools")
        self._timestamp_factory = timestamp_factory or (lambda: datetime.now(UTC))
        self._metrics = metrics or ToolMetrics()

    def log_result(
        self,
        request_id: str,
        user_id: UUID,
        conversation_id: UUID,
        tool_name: str,
        status: str,
        duration_ms: int,
        failure_classification: str | None = None,
    ) -> None:
        self._metrics.record(status, duration_ms)
        self._logger.info(
            "tool_call_completed",
            extra=self._record(
                request_id=request_id,
                user_id=user_id,
                conversation_id=conversation_id,
                tool_name=tool_name,
                status=status,
                duration_ms=duration_ms,
                failure_classification=failure_classification,
            ),
        )

    def metrics_snapshot(self) -> dict[str, int]:
        return self._metrics.snapshot()

    def _record(
        self,
        request_id: str,
        user_id: UUID,
        conversation_id: UUID,
        tool_name: str,
        status: str,
        duration_ms: int,
        failure_classification: str | None,
    ) -> dict[str, object]:
        return {
            "timestamp": self._timestamp_factory().astimezone(UTC).isoformat(),
            "request_id": request_id,
            "user_id": str(user_id),
            "conversation_id": str(conversation_id),
            "tool_name": tool_name,
            "status": status,
            "duration_ms": duration_ms,
            "attempt": 1,
            "max_attempts": 1,
            "failure_classification": failure_classification,
        }
