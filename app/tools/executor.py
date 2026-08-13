from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from enum import StrEnum
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, Field, JsonValue, ValidationError, model_validator

from app.llm.base import LLMToolResult
from app.tools.observability import ToolObservability
from app.tools.policy import ToolPolicyDecision, ToolPolicyStatus, ValidatedToolCall
from app.tools.registry import ToolRegistry, ToolRegistryError

PUBLIC_TOOL_EXECUTION_ERROR = "Não foi possível executar a ferramenta solicitada."
ToolHandler = Callable[[ValidatedToolCall], BaseModel | Awaitable[BaseModel]]
LatencyClock = Callable[[], float]


class ToolFailureClassification(StrEnum):
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    POLICY = "policy"
    INTERNAL = "internal"


class ToolExecutionStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    REJECTED = "rejected"


class ToolHandlerError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ToolTransientError(ToolHandlerError):
    pass


class ToolPermanentError(ToolHandlerError):
    pass


class ToolExecutorConfigurationError(ValueError):
    pass


class ToolExecutionRejectedError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(PUBLIC_TOOL_EXECUTION_ERROR)
        self.code = code


class ToolExecutionResult(BaseModel):
    status: ToolExecutionStatus
    data: JsonValue | None = None
    error_code: str | None = None
    failure_classification: ToolFailureClassification | None = None
    duration_ms: int = Field(ge=0)
    attempt: Literal[1] = 1

    @model_validator(mode="after")
    def validate_result(self) -> ToolExecutionResult:
        if self.status is ToolExecutionStatus.SUCCESS:
            if (
                self.data is None
                or self.error_code is not None
                or self.failure_classification is not None
            ):
                raise ValueError("O resultado de sucesso da tool é inválido.")
            return self
        if self.data is not None or self.error_code is None or self.failure_classification is None:
            raise ValueError("O resultado de falha da tool é inválido.")
        return self

    def to_llm_result(self) -> LLMToolResult:
        if self.status is ToolExecutionStatus.SUCCESS:
            return LLMToolResult(status="success", result={"data": self.data})
        return LLMToolResult(
            status="rejected" if self.status is ToolExecutionStatus.REJECTED else "error",
            result={
                "error": {
                    "code": self.error_code,
                    "classification": self.failure_classification,
                }
            },
        )


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        handlers: dict[str, ToolHandler],
        latency_clock: LatencyClock | None = None,
        observability: ToolObservability | None = None,
    ) -> None:
        self._registry = registry
        self._handlers = dict(handlers)
        self._latency_clock = latency_clock or perf_counter
        self._observability = observability or ToolObservability()
        self._validate_handlers()

    async def execute(
        self,
        decision: ToolPolicyDecision,
        request_id: str | None = None,
    ) -> ToolExecutionResult:
        if not isinstance(decision, ToolPolicyDecision):
            raise ToolExecutionRejectedError("validation_required")
        result = await self._execute(decision)
        if request_id is not None:
            self._observability.log_result(
                request_id=request_id,
                user_id=decision.tool_call.context.user_id,
                conversation_id=decision.tool_call.context.conversation_id,
                tool_name=decision.tool_call.name,
                status=result.status.value,
                duration_ms=result.duration_ms,
                failure_classification=(
                    result.failure_classification.value
                    if result.failure_classification is not None
                    else None
                ),
            )
        return result

    async def _execute(self, decision: ToolPolicyDecision) -> ToolExecutionResult:
        if (
            decision.status is not ToolPolicyStatus.AUTHORIZED
            or not decision.tool_call.is_validated
        ):
            return self._rejected("authorization_required", self._latency_clock())

        started_at = self._latency_clock()
        try:
            registration = self._registry.get(decision.tool_call.name)
        except ToolRegistryError:
            return self._rejected("tool_not_permitted", started_at)
        if not isinstance(decision.tool_call.arguments, registration.arguments_model):
            return self._rejected("validation_required", started_at)

        handler = self._handlers.get(registration.name)
        if handler is None:
            return self._error("tool_unavailable", ToolFailureClassification.PERMANENT, started_at)

        try:
            response = handler(decision.tool_call)
            result = await response if inspect.isawaitable(response) else response
            validated_result = registration.result_model.model_validate(result)
        except ToolTransientError as error:
            return self._error(error.code, ToolFailureClassification.TRANSIENT, started_at)
        except ToolPermanentError as error:
            return self._error(error.code, ToolFailureClassification.PERMANENT, started_at)
        except (ValidationError, ValueError, TypeError):
            return self._error(
                "invalid_tool_result", ToolFailureClassification.INTERNAL, started_at
            )
        except Exception:
            return self._error(
                "tool_execution_failed", ToolFailureClassification.INTERNAL, started_at
            )

        return ToolExecutionResult(
            status=ToolExecutionStatus.SUCCESS,
            data=validated_result.model_dump(mode="json"),
            duration_ms=self._duration_ms(started_at),
        )

    def _validate_handlers(self) -> None:
        for name in self._handlers:
            try:
                self._registry.get(name)
            except ToolRegistryError:
                raise ToolExecutorConfigurationError(
                    "A ferramenta configurada não é permitida."
                ) from None

    def _rejected(self, code: str, started_at: float) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolExecutionStatus.REJECTED,
            error_code=code,
            failure_classification=ToolFailureClassification.POLICY,
            duration_ms=self._duration_ms(started_at),
        )

    def _error(
        self,
        code: str,
        classification: ToolFailureClassification,
        started_at: float,
    ) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolExecutionStatus.ERROR,
            error_code=code,
            failure_classification=classification,
            duration_ms=self._duration_ms(started_at),
        )

    def _duration_ms(self, started_at: float) -> int:
        return max(0, round((self._latency_clock() - started_at) * 1000))
