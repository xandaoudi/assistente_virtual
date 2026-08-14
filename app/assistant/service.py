from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

from app.assistant.prompts import build_llm_request
from app.llm.base import (
    LLMInvalidResponseError,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolResult,
    LLMToolResultMessage,
    LLMUsage,
)
from app.models import Conversation, MessageRole, ToolCallStatus, User
from app.observability import LLMObservability
from app.repositories import (
    ConversationRepository,
    MessageRepository,
    ToolCallRepository,
    UserRepository,
)
from app.services import AppointmentResolutionStatus, AppointmentService
from app.tools.executor import ToolExecutionResult, ToolExecutionStatus, ToolExecutor
from app.tools.observability import ToolObservability
from app.tools.policy import (
    ConversationContextValidator,
    PendingConfirmation,
    ToolCallContext,
    ToolPolicy,
    ToolPolicyClass,
    ToolPolicyError,
    ToolPolicyStatus,
    ToolRejectedError,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import AppointmentData, CancelAppointmentArguments

Clock = Callable[[], datetime]
MAX_TOOL_CALLS_PER_REQUEST = 1
PENDING_CONFIRMATION_RESPONSE = "Confirme a ação pendente para continuar."
TOOL_CALL_LIMIT_RESPONSE = "Não foi possível concluir a solicitação com segurança."


class AssistantResponse(BaseModel):
    conversation_id: UUID
    response: str
    status: Literal["completed", "pending_confirmation"] = "completed"
    confirmation_id: UUID | None = None
    provider: str
    model: str
    request_id: str | None = None
    provider_request_id: str | None = None
    usage: LLMUsage | None = None
    confirmation_options: list[AppointmentData] = Field(default_factory=list)


class AssistantService:
    def __init__(
        self,
        provider: LLMProvider,
        user_repository: UserRepository,
        conversation_repository: ConversationRepository,
        message_repository: MessageRepository,
        timezone: str,
        context_message_limit: int,
        tool_registry: ToolRegistry | None = None,
        tool_policy: ToolPolicy | None = None,
        tool_executor: ToolExecutor | None = None,
        tool_call_repository: ToolCallRepository | None = None,
        max_tool_calls_per_request: int = MAX_TOOL_CALLS_PER_REQUEST,
        clock: Clock | None = None,
        observability: LLMObservability | None = None,
        tool_observability: ToolObservability | None = None,
        request_id_factory: Callable[[], str] | None = None,
        appointment_service: AppointmentService | None = None,
    ) -> None:
        if max_tool_calls_per_request != MAX_TOOL_CALLS_PER_REQUEST:
            raise ValueError("O limite de chamadas de tool deve ser igual a um.")
        self._provider = provider
        self._user_repository = user_repository
        self._conversation_repository = conversation_repository
        self._message_repository = message_repository
        self._timezone = timezone
        self._context_message_limit = context_message_limit
        self._tool_registry = tool_registry or ToolRegistry()
        self._tool_policy = tool_policy or ToolPolicy(
            registry=self._tool_registry,
            context_validator=ConversationContextValidator(conversation_repository),
        )
        self._tool_observability = tool_observability or ToolObservability()
        self._tool_executor = tool_executor or ToolExecutor(
            self._tool_registry,
            handlers={},
            observability=self._tool_observability,
        )
        self._tool_call_repository = tool_call_repository
        self._max_tool_calls_per_request = max_tool_calls_per_request
        self._clock = clock or (lambda: datetime.now(ZoneInfo(timezone)))
        self._observability = observability or LLMObservability()
        self._request_id_factory = request_id_factory or (lambda: str(uuid4()))
        self._appointment_service = appointment_service

    async def receive_message(
        self,
        message: str,
        conversation_id: UUID | None = None,
        request_id: str | None = None,
        confirmation_id: UUID | None = None,
        selected_appointment_id: UUID | None = None,
    ) -> AssistantResponse:
        content = message.strip()
        if not content:
            raise ValueError("A mensagem não pode estar vazia.")

        user = self._user_repository.get_or_create_internal_user()
        if confirmation_id is not None:
            if conversation_id is None:
                raise ValueError("A confirmação exige uma conversa existente.")
            return await self._confirm_pending_tool(
                user=user,
                conversation_id=conversation_id,
                confirmation_id=confirmation_id,
                confirmation_text=content,
                request_id=request_id,
                selected_appointment_id=selected_appointment_id,
            )

        conversation = self._get_or_create_conversation(user, conversation_id)
        self._message_repository.create(conversation.id, MessageRole.USER, content)
        self._message_repository.commit()

        correlation_id = request_id or self._request_id_factory()
        initial_request = self._build_request(conversation.id, self._tool_registry.definitions())
        llm_response = await self._generate(initial_request, user, correlation_id)
        if llm_response.is_tool_call:
            completion = await self._complete_tool_call(
                response=llm_response,
                user=user,
                conversation=conversation,
                correlation_id=correlation_id,
            )
            if isinstance(completion, PendingConfirmation):
                self._message_repository.create(
                    conversation.id,
                    MessageRole.ASSISTANT,
                    PENDING_CONFIRMATION_RESPONSE,
                )
                self._message_repository.commit()
                return AssistantResponse(
                    conversation_id=conversation.id,
                    response=PENDING_CONFIRMATION_RESPONSE,
                    status="pending_confirmation",
                    confirmation_id=completion.id,
                    provider=llm_response.provider,
                    model=llm_response.model,
                    request_id=correlation_id,
                    provider_request_id=llm_response.request_id,
                    usage=llm_response.usage,
                    confirmation_options=self._confirmation_options(completion),
                )
            llm_response = completion
        self._persist_assistant_response(conversation.id, llm_response)

        return AssistantResponse(
            conversation_id=conversation.id,
            response=llm_response.text,
            provider=llm_response.provider,
            model=llm_response.model,
            request_id=correlation_id,
            provider_request_id=llm_response.request_id,
            usage=llm_response.usage,
        )

    def _build_request(self, conversation_id: UUID, tools: list) -> LLMRequest:
        return build_llm_request(
            messages=self._message_repository.list_recent(conversation_id),
            timezone=self._timezone,
            context_message_limit=self._context_message_limit,
            tools=tools,
            now=self._clock(),
        )

    async def _complete_tool_call(
        self,
        response: LLMResponse,
        user: User,
        conversation: Conversation,
        correlation_id: str,
    ) -> LLMResponse | PendingConfirmation:
        if response.tool_call is None:
            raise LLMInvalidResponseError("A resposta da LLM não possui uma tool válida.")
        tool_call = response.tool_call
        context = ToolCallContext(user_id=user.id, conversation_id=conversation.id)
        try:
            tool_call, is_ambiguous, selection_ids, selection_options = (
                self._prepare_appointment_cancellation(tool_call, user.id)
            )
            decision = self._tool_policy.authorize(
                tool_call,
                context,
                is_ambiguous=is_ambiguous,
                selection_ids=selection_ids,
                selection_options=selection_options,
            )
        except ToolPolicyError as error:
            result = LLMToolResult(status="rejected", result={"error": {"code": error.code}})
            self._record_tool_call(
                user.id,
                conversation.id,
                tool_call.name,
                tool_call.arguments,
                ToolCallStatus.REJECTED,
                result.model_dump(mode="json"),
                0,
                correlation_id,
                "policy",
            )
            self._tool_observability.log_result(
                request_id=correlation_id,
                user_id=user.id,
                conversation_id=conversation.id,
                tool_name=tool_call.name,
                status="rejected",
                duration_ms=0,
                failure_classification="policy",
            )
            return await self._continue_after_tool_result(
                conversation, user, correlation_id, tool_call.id, tool_call.name, result, 1
            )

        if decision.status is ToolPolicyStatus.PENDING_CONFIRMATION:
            self._record_tool_call(
                user.id,
                conversation.id,
                tool_call.name,
                tool_call.arguments,
                ToolCallStatus.PENDING_CONFIRMATION,
                None,
                0,
                correlation_id,
            )
            self._tool_observability.log_result(
                request_id=correlation_id,
                user_id=user.id,
                conversation_id=conversation.id,
                tool_name=tool_call.name,
                status="pending_confirmation",
                duration_ms=0,
            )
            if decision.pending_confirmation is None:
                raise LLMInvalidResponseError("A confirmação pendente da tool é inválida.")
            return decision.pending_confirmation

        self._record_tool_call(
            user.id,
            conversation.id,
            tool_call.name,
            tool_call.arguments,
            ToolCallStatus.ATTEMPTED,
            None,
            0,
            correlation_id,
        )
        execution_result = await self._tool_executor.execute(decision, request_id=correlation_id)
        result = execution_result.to_llm_result()
        self._record_tool_call(
            user.id,
            conversation.id,
            tool_call.name,
            tool_call.arguments,
            self._to_audit_status(execution_result),
            result.model_dump(mode="json"),
            execution_result.duration_ms,
            correlation_id,
            self._failure_classification(execution_result),
        )
        return await self._continue_after_tool_result(
            conversation, user, correlation_id, tool_call.id, tool_call.name, result, 1
        )

    async def _confirm_pending_tool(
        self,
        user: User,
        conversation_id: UUID,
        confirmation_id: UUID,
        confirmation_text: str,
        request_id: str | None,
        selected_appointment_id: UUID | None,
    ) -> AssistantResponse:
        conversation = self._conversation_repository.get_for_user(conversation_id, user.id)
        context = ToolCallContext(user_id=user.id, conversation_id=conversation.id)
        pending = self._tool_policy.pending_confirmation(context, include_expired=True)
        selected_arguments = None
        if (
            pending is not None
            and pending.tool_call.name == "cancel_appointment"
            and pending.selection_ids
            and selected_appointment_id is not None
        ):
            selected_arguments = CancelAppointmentArguments(appointment_id=selected_appointment_id)
        try:
            decision = self._tool_policy.confirm_decision(
                context,
                confirmation_text,
                confirmation_id,
                selection_id=selected_appointment_id,
                selected_arguments=selected_arguments,
            )
        except ToolPolicyError:
            if pending is not None:
                arguments = pending.tool_call.arguments.model_dump(mode="json")
                correlation_id = request_id or self._request_id_factory()
                self._record_tool_call(
                    user.id,
                    conversation.id,
                    pending.tool_call.name,
                    arguments,
                    ToolCallStatus.REJECTED,
                    {"error": {"code": "confirmation_rejected"}},
                    0,
                    correlation_id,
                    "policy",
                )
                self._tool_observability.log_result(
                    request_id=correlation_id,
                    user_id=user.id,
                    conversation_id=conversation.id,
                    tool_name=pending.tool_call.name,
                    status="rejected",
                    duration_ms=0,
                    failure_classification="policy",
                )
            raise
        self._message_repository.create(conversation.id, MessageRole.USER, confirmation_text)
        self._message_repository.commit()
        correlation_id = request_id or self._request_id_factory()
        tool_call = decision.tool_call
        arguments = tool_call.arguments.model_dump(mode="json")
        self._record_tool_call(
            user.id,
            conversation.id,
            tool_call.name,
            arguments,
            ToolCallStatus.ATTEMPTED,
            None,
            0,
            correlation_id,
        )
        execution_result = await self._tool_executor.execute(decision, request_id=correlation_id)
        result = execution_result.to_llm_result()
        self._record_tool_call(
            user.id,
            conversation.id,
            tool_call.name,
            arguments,
            self._to_audit_status(execution_result),
            result.model_dump(mode="json"),
            execution_result.duration_ms,
            correlation_id,
            self._failure_classification(execution_result),
        )
        llm_response = await self._continue_after_tool_result(
            conversation,
            user,
            correlation_id,
            tool_call.call_id,
            tool_call.name,
            result,
            1,
        )
        self._persist_assistant_response(conversation.id, llm_response)
        return AssistantResponse(
            conversation_id=conversation.id,
            response=llm_response.text,
            provider=llm_response.provider,
            model=llm_response.model,
            request_id=correlation_id,
            provider_request_id=llm_response.request_id,
            usage=llm_response.usage,
        )

    async def _continue_after_tool_result(
        self,
        conversation: Conversation,
        user: User,
        correlation_id: str,
        tool_call_id: str,
        tool_name: str,
        result: LLMToolResult,
        tool_calls_used: int,
    ) -> LLMResponse:
        self._message_repository.create(
            conversation.id,
            MessageRole.TOOL,
            self._serialize_tool_result(tool_call_id, tool_name, result),
        )
        self._message_repository.commit()
        continuation_response = await self._generate(
            self._build_request(conversation.id, []), user, correlation_id
        )
        if (
            continuation_response.is_tool_call
            and tool_calls_used >= self._max_tool_calls_per_request
        ):
            if continuation_response.tool_call is not None:
                self._record_tool_call(
                    user.id,
                    conversation.id,
                    continuation_response.tool_call.name,
                    continuation_response.tool_call.arguments,
                    ToolCallStatus.REJECTED,
                    {"error": {"code": "tool_call_limit_reached"}},
                    0,
                    correlation_id,
                    "policy",
                )
                self._tool_observability.log_result(
                    request_id=correlation_id,
                    user_id=user.id,
                    conversation_id=conversation.id,
                    tool_name=continuation_response.tool_call.name,
                    status="rejected",
                    duration_ms=0,
                    failure_classification="policy",
                )
            return LLMResponse(
                text=TOOL_CALL_LIMIT_RESPONSE,
                provider=continuation_response.provider,
                model=continuation_response.model,
                request_id=continuation_response.request_id,
                usage=continuation_response.usage,
            )
        return continuation_response

    async def _generate(
        self,
        request: LLMRequest,
        user: User,
        correlation_id: str,
    ) -> LLMResponse:
        started_at = self._observability.start_latency_measurement()
        try:
            response = await self._provider.generate(request)
        except Exception as error:
            self._observability.log_failure(
                request_id=correlation_id,
                user_id=user.id,
                started_at=started_at,
                provider=self._provider_name,
                model=self._model_name,
                error=error,
            )
            raise
        self._observability.log_success(
            request_id=correlation_id,
            user_id=user.id,
            started_at=started_at,
            provider=response.provider,
            model=response.model,
            usage=response.usage,
            provider_request_id=response.request_id,
        )
        return response

    def _persist_assistant_response(self, conversation_id: UUID, response: LLMResponse) -> None:
        if not response.is_text_response or response.text is None:
            raise LLMInvalidResponseError("A resposta final da LLM é inválida.")
        self._message_repository.create(conversation_id, MessageRole.ASSISTANT, response.text)
        self._message_repository.commit()

    def _record_tool_call(
        self,
        user_id: UUID,
        conversation_id: UUID,
        tool_name: str,
        arguments: dict[str, object],
        status: ToolCallStatus,
        result: dict[str, object] | None,
        duration_ms: int,
        request_id: str,
        failure_classification: str | None = None,
    ) -> None:
        if self._tool_call_repository is None:
            raise RuntimeError("O repositório de auditoria de tools não foi configurado.")
        self._tool_call_repository.create(
            user_id=user_id,
            conversation_id=conversation_id,
            tool_name=tool_name,
            arguments=arguments,
            status=status,
            result=result,
            duration_ms=duration_ms,
            request_id=request_id,
            failure_classification=failure_classification,
        )
        self._message_repository.commit()

    @staticmethod
    def _serialize_tool_result(tool_call_id: str, tool_name: str, result: LLMToolResult) -> str:
        return LLMToolResultMessage(
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            result=result,
        ).model_dump_json()

    @staticmethod
    def _to_audit_status(result: ToolExecutionResult) -> ToolCallStatus:
        if result.status is ToolExecutionStatus.SUCCESS:
            return ToolCallStatus.SUCCESS
        if result.status is ToolExecutionStatus.REJECTED:
            return ToolCallStatus.REJECTED
        return ToolCallStatus.ERROR

    @staticmethod
    def _failure_classification(result: ToolExecutionResult) -> str | None:
        return (
            result.failure_classification.value
            if result.failure_classification is not None
            else None
        )

    def _get_or_create_conversation(
        self,
        user: User,
        conversation_id: UUID | None,
    ) -> Conversation:
        if conversation_id is None:
            return self._conversation_repository.create(user.id)
        return self._conversation_repository.get_for_user(conversation_id, user.id)

    def _prepare_appointment_cancellation(
        self,
        tool_call,
        user_id: UUID,
    ) -> tuple[object, bool, frozenset[UUID], tuple[dict[str, object], ...]]:
        is_ambiguous = self._tool_policy.classify(tool_call.name) is ToolPolicyClass.AMBIGUOUS
        if tool_call.name != "cancel_appointment" or self._appointment_service is None:
            return tool_call, is_ambiguous, frozenset(), ()
        try:
            arguments = CancelAppointmentArguments.model_validate(tool_call.arguments)
        except ValidationError:
            return tool_call, False, frozenset(), ()
        resolution = self._appointment_service.resolve_cancellation(user_id, arguments)
        if resolution.status is AppointmentResolutionStatus.NOT_FOUND:
            raise ToolRejectedError("appointment_reference_not_found")
        if resolution.status is AppointmentResolutionStatus.AMBIGUOUS:
            options = tuple(
                candidate.model_dump(mode="json") for candidate in resolution.candidates
            )
            selection_ids = frozenset(
                UUID(candidate.appointment_id) for candidate in resolution.candidates
            )
            return tool_call, True, selection_ids, options
        if resolution.appointment_id is None:
            raise ToolRejectedError("appointment_reference_invalid")
        return (
            tool_call.model_copy(
                update={"arguments": {"appointment_id": str(resolution.appointment_id)}}
            ),
            False,
            frozenset(),
            (),
        )

    @staticmethod
    def _confirmation_options(pending: PendingConfirmation) -> list[AppointmentData]:
        return [AppointmentData.model_validate(option) for option in pending.selection_options]

    @property
    def _provider_name(self) -> str:
        return getattr(self._provider, "name", self._provider.__class__.__name__)

    @property
    def _model_name(self) -> str:
        return getattr(self._provider, "model", "unknown")
