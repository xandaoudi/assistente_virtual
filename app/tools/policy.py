from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError

from app.llm.base import LLMToolCall
from app.repositories import ConversationNotFoundError, ConversationRepository
from app.tools.registry import ToolCategory, ToolRegistry, ToolRegistryError

PUBLIC_TOOL_POLICY_ERROR = "Não foi possível processar a solicitação de ferramenta."
EXPLICIT_CONFIRMATION_TEXTS = frozenset({"confirmar", "confirmo"})
_VALIDATED_TOOL_CALL_SEAL = object()


class ToolPolicyError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(PUBLIC_TOOL_POLICY_ERROR)
        self.code = code


class ToolAuthorizationError(ToolPolicyError):
    pass


class ToolArgumentsValidationError(ToolPolicyError):
    pass


class ToolRejectedError(ToolPolicyError):
    pass


class ToolConfirmationError(ToolPolicyError):
    pass


class ToolPolicyClass(StrEnum):
    NO_CONFIRMATION = "no_confirmation"
    AMBIGUOUS = "ambiguous"
    PROHIBITED = "prohibited"


class ToolPolicyStatus(StrEnum):
    AUTHORIZED = "authorized"
    PENDING_CONFIRMATION = "pending_confirmation"


class ToolCallContext(BaseModel):
    user_id: UUID
    conversation_id: UUID


@dataclass(frozen=True)
class ValidatedToolCall:
    call_id: str
    name: str
    arguments: BaseModel
    context: ToolCallContext
    _seal: object | None = field(default=None, repr=False, compare=False)

    @property
    def is_validated(self) -> bool:
        return self._seal is _VALIDATED_TOOL_CALL_SEAL


@dataclass(frozen=True)
class PendingConfirmation:
    id: UUID
    tool_call: ValidatedToolCall
    created_at: datetime


@dataclass(frozen=True)
class ToolPolicyDecision:
    status: ToolPolicyStatus
    tool_call: ValidatedToolCall
    pending_confirmation: PendingConfirmation | None = None

    @property
    def can_execute(self) -> bool:
        return self.status is ToolPolicyStatus.AUTHORIZED


class ConversationContextValidator:
    def __init__(self, conversation_repository: ConversationRepository) -> None:
        self._conversation_repository = conversation_repository

    def validate(self, context: ToolCallContext) -> None:
        try:
            self._conversation_repository.get_for_user(context.conversation_id, context.user_id)
        except ConversationNotFoundError:
            raise ToolAuthorizationError("invalid_conversation_context") from None


class PendingConfirmationStore:
    def __init__(self) -> None:
        self._pending_by_conversation: dict[UUID, PendingConfirmation] = {}

    def get(self, context: ToolCallContext) -> PendingConfirmation | None:
        pending = self._pending_by_conversation.get(context.conversation_id)
        if pending is not None and pending.tool_call.context.user_id != context.user_id:
            raise ToolAuthorizationError("invalid_confirmation_context")
        return pending

    def create(self, tool_call: ValidatedToolCall, now: datetime) -> PendingConfirmation:
        if self.get(tool_call.context) is not None:
            raise ToolConfirmationError("pending_confirmation_exists")
        pending = PendingConfirmation(id=uuid4(), tool_call=tool_call, created_at=now)
        self._pending_by_conversation[tool_call.context.conversation_id] = pending
        return pending

    def remove(
        self,
        context: ToolCallContext,
        confirmation_id: UUID | None = None,
    ) -> PendingConfirmation:
        pending = self.get(context)
        if pending is None:
            raise ToolConfirmationError("pending_confirmation_not_found")
        if confirmation_id is not None and pending.id != confirmation_id:
            raise ToolConfirmationError("invalid_confirmation_id")
        del self._pending_by_conversation[context.conversation_id]
        return pending


class ToolPolicy:
    def __init__(
        self,
        registry: ToolRegistry,
        context_validator: ConversationContextValidator,
        pending_confirmations: PendingConfirmationStore | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._registry = registry
        self._context_validator = context_validator
        self._pending_confirmations = pending_confirmations or PendingConfirmationStore()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def classify(self, tool_name: str) -> ToolPolicyClass:
        try:
            category = self._registry.get(tool_name).category
        except ToolRegistryError:
            return ToolPolicyClass.PROHIBITED
        if category is ToolCategory.AMBIGUOUS_OPERATION:
            return ToolPolicyClass.AMBIGUOUS
        return ToolPolicyClass.NO_CONFIRMATION

    def authorize(
        self,
        tool_call: LLMToolCall,
        context: ToolCallContext,
        is_ambiguous: bool = False,
    ) -> ToolPolicyDecision:
        self._context_validator.validate(context)
        if self._pending_confirmations.get(context) is not None:
            raise ToolConfirmationError("pending_confirmation_exists")

        policy_class = self.classify(tool_call.name)
        if policy_class is ToolPolicyClass.PROHIBITED:
            raise ToolRejectedError("tool_not_permitted")

        try:
            registration = self._registry.get(tool_call.name)
            arguments = registration.arguments_model.model_validate(tool_call.arguments)
        except ToolRegistryError:
            raise ToolRejectedError("tool_not_permitted") from None
        except ValidationError:
            raise ToolArgumentsValidationError("invalid_tool_arguments") from None

        validated_call = ValidatedToolCall(
            call_id=tool_call.id,
            name=registration.name,
            arguments=arguments,
            context=context,
            _seal=_VALIDATED_TOOL_CALL_SEAL,
        )
        if policy_class is ToolPolicyClass.AMBIGUOUS and is_ambiguous:
            pending = self._pending_confirmations.create(validated_call, self._clock())
            return ToolPolicyDecision(
                status=ToolPolicyStatus.PENDING_CONFIRMATION,
                tool_call=validated_call,
                pending_confirmation=pending,
            )
        return ToolPolicyDecision(status=ToolPolicyStatus.AUTHORIZED, tool_call=validated_call)

    def confirm(
        self,
        context: ToolCallContext,
        text: str,
        confirmation_id: UUID | None = None,
    ) -> ValidatedToolCall:
        self._context_validator.validate(context)
        if self._normalize_confirmation_text(text) not in EXPLICIT_CONFIRMATION_TEXTS:
            raise ToolConfirmationError("confirmation_text_not_explicit")
        return self._pending_confirmations.remove(context, confirmation_id).tool_call

    def confirm_decision(
        self,
        context: ToolCallContext,
        text: str,
        confirmation_id: UUID,
    ) -> ToolPolicyDecision:
        tool_call = self.confirm(context, text, confirmation_id)
        return ToolPolicyDecision(status=ToolPolicyStatus.AUTHORIZED, tool_call=tool_call)

    def pending_confirmation(self, context: ToolCallContext) -> PendingConfirmation | None:
        self._context_validator.validate(context)
        return self._pending_confirmations.get(context)

    @staticmethod
    def _normalize_confirmation_text(text: str) -> str:
        return " ".join(text.casefold().split())
